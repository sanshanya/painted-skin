"""The SVG reader accepts geometry, never the contents of a rendered image."""

import math
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from painted_skin import svg
from painted_skin.arc import Arc


def drawing(content):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60">{content}</svg>'


class ProfileTests(unittest.TestCase):
    def test_number_grammar_and_smooth_commands(self):
        a = svg.path("m1e1,20 5-2 h8 v-2 q1,4 2,0 t3,0 c2,1 4.5.5 5,0 s6,2 9,0 z")
        b = svg.path(
            "M10 20 L15 18 L23 18 L23 16 Q24 20 25 16 Q26 12 28 16 "
            "C30 17 32.5 16.5 33 16 C33.5 15.5 39 18 42 16 Z"
        )
        self.assertEqual(a, b)
        self.assertTrue(a.closed)
        self.assertEqual(a.segments[-1], ((42, 16), (10, 20)))
        self.assertEqual(svg.path("M0 0 S3 4 5 6T7 8"), svg.path("M0 0 C0 0 3 4 5 6 Q5 6 7 8"))

    def test_centered_ellipses_and_preview_only_attributes(self):
        e = '<ellipse id="e" cx="42" cy="21" rx="24" ry="18" transform="rotate(30,42,21)"/>'
        tree = drawing(e)
        self.assertEqual(svg.parse(tree, (100, 60)), {"e": svg.Ellipse(42, 21, 24, 18, 30)})
        xml = '<?xml version="1.0" encoding="utf-8"?>' + tree.replace(
            "<ellipse", '<ellipse stroke="#0000aa" fill="none" stroke-width="4"'
        )
        self.assertEqual(svg.parse(tree, (100, 60)), svg.parse(xml.encode(), (100, 60)))
        with TemporaryDirectory() as d:
            file = Path(d) / "g.svg"
            file.write_text(xml)
            self.assertEqual(svg.read(file, (100, 60)), svg.parse(tree, (100, 60)))

    def test_invalid_commands_and_degenerate_data(self):
        for d in (
            "M2,2",
            "M2 3L",
            "M0 0 M1 1L3 4",
            "M20,2, Z",
            "m2 3v0",
            "m1,3a3 4 0 0 0 5 2",
            "m1 3l2,,3",
            "M2,1!L2,5",
            "M0 0L1e1000 2",
            "M0 0L..7 3",
            "M0 0L2 3zL3 4",
            "L1 2",
            "M0 0L1 2,",
            "M0 0L2z",
            "M0 0L2 3zzz",
            "m0 0 h250000 h250000",
            "M1 1C2 3 2 3 4",
            "M1 1Z",
        ):
            with self.subTest(d=d), self.assertRaises(ValueError):
                svg.path(d)
        with self.assertRaises(ValueError):
            svg.path("M0 0" + "h1" * 1025)

    def test_reject_active_content_and_ambiguous_dimensions(self):
        p = '<path id="p" d="M 0 0 L 1 1"/>'
        for content in (
            "",
            p + p,
            p + '<image id="s" href="data:image/png;base64,eA=="/>',
            '<script id="x">bad()</script>',
            p.replace("id=", 'onload="bad()" id='),
            p.replace("id=", 'stroke="url(#x)" id='),
            '<use id="u" href="#p"/>',
            '<foreignObject id="x"/>',
            p + "hello",
            '<path d="M0 0H3"/>',
            '<path id="p" d="M0 0H3"><animate/></path>',
            '<ellipse id="q" cx="1" cy="2" rx="3" ry="0"/>',
            '<ellipse id="q" cx="1" cy="2" rx="3" ry="5" transform="rotate(5 0 0)"/>',
            '<ellipse id="q" cx="1" cy="2" rx="3" ry="5" transform="translate(1 2)"/>',
        ):
            with self.subTest(content=content), self.assertRaises(ValueError):
                svg.parse(drawing(content), (100, 60))
        safe = drawing(p)
        for data in (
            "<!DOCTYPE svg>" + safe,
            "<?xml-stylesheet href='a'?>" + safe,
            safe + "\0",
            safe.replace("viewBox", 'width="20" viewBox'),
            safe.replace("100 60", "100 63"),
            "x" * (svg.MAX_BYTES + 1),
        ):
            with self.assertRaises(ValueError):
                svg.parse(data, (100, 60))


class ArcTests(unittest.TestCase):
    def test_endpoint_residual_and_normal(self):
        rail = Arc(svg.path("M10 10H80"))
        for xy, want in [
            ([28, 12], (18 / 70, 0, 2)),
            ([4, 7], (0, -6, -3)),
            ([91, 12], (1, 11, 2)),
        ]:
            local = rail.attach(xy)
            np.testing.assert_allclose(local, want, atol=1e-10)
            np.testing.assert_allclose(rail.point(*local), xy, atol=1e-10)
        self.assertEqual(rail.length, 70)
        with self.assertRaises(ValueError):
            rail.frame(1.01)

    def test_curvature_and_rigid_frame(self):
        arc = Arc(svg.path("M0 0 C0 0 12 20 24 0"))
        for u in (0, 0.123, 0.5, 0.92, 1):
            _, axes = arc.frame(u)
            np.testing.assert_allclose(axes.T @ axes, np.eye(2), atol=1e-10)
            self.assertAlmostEqual(np.linalg.det(axes), 1)
            self.assertAlmostEqual(math.dist(arc.point(u, -3, 4), arc.point(u, 0, 0)), 5)
        with self.assertRaises(ValueError):
            Arc(svg.Ellipse(1, 1, 1e-12, 1e-12))

    def test_ellipse_against_numerical_integration(self):
        # Independent high-resolution integration in parameter space.
        shape = svg.Ellipse(643, 321, 301, 38, -30.08)
        for ry in (38, 102.34, 301):
            g = replace(shape, ry=ry)
            arc = Arc(g)
            t = np.linspace(0, math.tau, 100001)
            v = np.hypot(g.rx * np.sin(t), g.ry * np.cos(t))
            lengths = np.r_[0, np.cumsum((v[:-1] + v[1:]) * (math.pi / 100000))]
            self.assertLess(abs(arc.length - lengths[-1]), 0.01)
            for u in np.linspace(0, 1, 65):
                theta = np.interp(u * lengths[-1], lengths, t)
                x = g.rx * math.cos(theta)
                y = ry * math.sin(theta)
                expected = (
                    g.cx + x * math.cos(g.angle) - y * math.sin(g.angle),
                    g.cy + x * math.sin(g.angle) + y * math.cos(g.angle),
                )
                self.assertLess(math.dist(arc.point(u), expected), 0.006)
