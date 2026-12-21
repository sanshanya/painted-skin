"""A short, cancellable proof made from the current instructions, never a frame cache."""

import base64
import shutil
import tempfile
from pathlib import Path

from gpu.frames import WORKER, painter
from painted_skin import project

from .evidence import measures
from .render import encoder, ordered_frames, probe, reference


def backend(cpu_only=False):
    if not all(shutil.which(app) for app in ("ffmpeg", "ffprobe")):
        return None
    tap = WORKER.parents[1] / "tap.so"
    return "GPU" if not cpu_only and WORKER.is_file() and tap.is_file() else "CPU"


def window(scene, anchor, fps):
    """Keep the authoring frame exact even on an odd index or across the loop seam."""
    rate = scene.config["fps"]
    if not 0 <= anchor < scene.count or fps <= 0 or rate % fps or fps % 2:
        raise ValueError("试播帧率与画稿不匹配")
    start = anchor - 3 * rate // 2
    return [(start + k * (rate // fps)) % scene.count for k in range(6 * fps)]


def samples(scene, options, indices, engine):
    if engine == "GPU":
        with painter() as draw:
            for _, meta, raw, report, _ in ordered_frames(scene, options, 3, indices):
                yield report["frame"], draw(meta, raw)[0], report["geometry"]
    else:
        for i in indices:
            events, poses, places = scene.frame(i / scene.count)
            score, _, _ = project.compile_score(events, scene.size)
            yield i, reference(scene, score), measures(scene, poses, places)


def render(scene, options, anchor, engine, notify):
    """Only the final MP4 leaves the temporary directory. Report source IDs, not clip time."""
    if engine not in ("GPU", "CPU"):
        raise ValueError("六秒试播需要 FFmpeg 和 ffprobe")
    fps = 20 if engine == "GPU" else 10
    indices = window(scene, anchor, fps)
    notify(dict(count=len(indices), done=0, engine=engine, fps=fps))
    edge, turn = (float("inf"), None), (-1, None)
    with tempfile.TemporaryDirectory(prefix="pond-") as temp:
        folder = Path(temp)
        with encoder(folder, fps, 1) as stream:
            seen = 0
            for i, image, geometry in samples(scene, options, indices, engine):
                if i != indices[seen]:
                    raise RuntimeError("试播帧顺序错误")
                for row in geometry.values():
                    edge = min(edge, (row["edge"], i))
                    turn = max(turn, (row["turn"], i))
                stream.write(image.data)
                seen += 1
                if seen % 3 == 0:
                    notify(dict(done=seen, frame=i))
        if seen != len(indices):
            raise RuntimeError("试播帧数不足")
        path = folder / "draft.mp4"
        probe(path, len(indices), fps, list(scene.size))
        notify(
            dict(
                video=base64.b64encode(path.read_bytes()).decode("ascii"),
                indices=indices,
                edge=edge,
                turn=turn,
            )
        )
