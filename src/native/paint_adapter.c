/*
 * paint_adapter.c — thin C adapter between the deterministic event engine
 * and libmypaint 1.6.1_1.
 *
 * The adapter intentionally keeps all state in libmypaint's own fixed tiled
 * surface (premultiplied 15-bit RGBA tiles) and exposes a small C ABI for
 * ctypes.  No reference-image data can enter through this ABI: callers can
 * only create a transparent surface, load a brush preset JSON, submit
 * samples, and export pixels.
 *
 * Build: see scripts/build_adapter.sh
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#include <mypaint-brush.h>
#include <mypaint-fixed-tiled-surface.h>

/*
 * Mirror of the private struct MyPaintFixedTiledSurface from
 * libmypaint-1.6.1/mypaint-fixed-tiled-surface.c.  The installed header only
 * forward-declares it and exposes no pixel accessor, so we pin this layout
 * and verify it at runtime with the tile-buffer sanity checks below.
 */
typedef struct {
    MyPaintTiledSurface parent;
    size_t tile_size;
    uint16_t *tile_buffer;
    uint16_t *null_tile;
    int tiles_width;
    int tiles_height;
    int width;
    int height;
} FixedTiledMirror;

static uint16_t *fixed_buffer(void *surface) {
    return ((FixedTiledMirror *)surface)->tile_buffer;
}

static size_t fixed_buffer_bytes(void *surface) {
    FixedTiledMirror *self = (FixedTiledMirror *)surface;
    return (size_t)self->tiles_width * (size_t)self->tiles_height
           * self->tile_size;
}

/* ------------------------------------------------------------------ */
/* Surface lifecycle                                                   */
/* ------------------------------------------------------------------ */

void *adapter_surface_new(int width, int height) {
    if (width <= 0 || height <= 0) {
        return NULL;
    }
    MyPaintFixedTiledSurface *s = mypaint_fixed_tiled_surface_new(width, height);
    if (!s) {
        return NULL;
    }
    FixedTiledMirror *m = (FixedTiledMirror *)s;
    if (m->width != width || m->height != height || !m->tile_buffer) {
        return NULL;
    }
    /* Start from a truly transparent blank canvas (the upstream example
     * initialises to opaque white, which is not what a layer buffer needs). */
    memset(m->tile_buffer, 0, fixed_buffer_bytes(s));
    return (void *)s;
}

void adapter_surface_free(void *surface) {
    if (!surface) return;
    MyPaintSurface *s = (MyPaintSurface *)surface;
    mypaint_surface_unref(s);
}

void adapter_surface_clear(void *surface) {
    if (!surface) return;
    memset(fixed_buffer(surface), 0, fixed_buffer_bytes(surface));
}

int adapter_surface_width(void *surface) {
    return ((FixedTiledMirror *)surface)->width;
}

int adapter_surface_height(void *surface) {
    return ((FixedTiledMirror *)surface)->height;
}

int adapter_surface_tile_size(void *surface) {
    return (int)((FixedTiledMirror *)surface)->parent.tile_size;
}

/*
 * Export the premultiplied 15-bit RGBA tile buffer as straight RGBA8.
 * libmypaint's brush modes keep premultiplied alpha with channels in
 * [0, 2^15]; alpha is the maximum channel.  We un-premultiply with a
 * float division and round half away from zero for stable output.
 */
void adapter_surface_export_rgba8(void *surface, uint8_t *out) {
    FixedTiledMirror *m = (FixedTiledMirror *)surface;
    const int w = m->width;
    const int h = m->height;
    const int tile = (int)m->parent.tile_size;
    const int tw = m->tiles_width;
    const size_t tile_pixels = (size_t)tile * (size_t)tile;
    const uint16_t *buf = m->tile_buffer;

    for (int y = 0; y < h; ++y) {
        const int ty = y / tile;
        const int py = y - ty * tile;
        for (int x = 0; x < w; ++x) {
            const int tx = x / tile;
            const int px = x - tx * tile;
            const size_t idx = ((size_t)ty * (size_t)tw + (size_t)tx) * tile_pixels * 4u
                               + ((size_t)py * (size_t)tile + (size_t)px) * 4u;
            const uint16_t a15 = buf[idx + 3];
            uint8_t *dst = out + ((size_t)y * (size_t)w + (size_t)x) * 4u;
            if (a15 == 0) {
                dst[0] = dst[1] = dst[2] = dst[3] = 0;
                continue;
            }
            /* c_premultiplied = c_straight * a15 / 32768, so
             * c_straight * 255 = c_premultiplied * 255 / a15. */
            const float inv_a = 255.0f / (float)a15;
            float r = (float)buf[idx + 0] * inv_a;
            float g = (float)buf[idx + 1] * inv_a;
            float b = (float)buf[idx + 2] * inv_a;
            float a = (float)a15 * (255.0f / 32768.0f);
            if (r < 0.0f) r = 0.0f;
            if (g < 0.0f) g = 0.0f;
            if (b < 0.0f) b = 0.0f;
            if (a < 0.0f) a = 0.0f;
            if (r > 255.0f) r = 255.0f;
            if (g > 255.0f) g = 255.0f;
            if (b > 255.0f) b = 255.0f;
            if (a > 255.0f) a = 255.0f;
            dst[0] = (uint8_t)(r + 0.5f);
            dst[1] = (uint8_t)(g + 0.5f);
            dst[2] = (uint8_t)(b + 0.5f);
            dst[3] = (uint8_t)(a + 0.5f);
        }
    }
}

/* Debug helper: sample the premultiplied buffer directly (used by tests to
 * verify the mirror layout against libmypaint's blend maths). */
void adapter_surface_sample_raw(void *surface, int x, int y, uint16_t *out4) {
    FixedTiledMirror *m = (FixedTiledMirror *)surface;
    if (x < 0 || y < 0 || x >= m->width || y >= m->height) {
        out4[0] = out4[1] = out4[2] = out4[3] = 0;
        return;
    }
    const int tile = (int)m->parent.tile_size;
    const int tw = m->tiles_width;
    const size_t tile_pixels = (size_t)tile * (size_t)tile;
    const int tx = x / tile, ty = y / tile;
    const int px = x - tx * tile, py = y - ty * tile;
    const size_t idx = ((size_t)ty * (size_t)tw + (size_t)tx) * tile_pixels * 4u
                       + ((size_t)py * (size_t)tile + (size_t)px) * 4u;
    for (int i = 0; i < 4; ++i) out4[i] = m->tile_buffer[idx + i];
}

/* ------------------------------------------------------------------ */
/* Brush lifecycle                                                     */
/* ------------------------------------------------------------------ */

void *adapter_brush_new(void) {
    return (void *)mypaint_brush_new();
}

void adapter_brush_free(void *brush) {
    if (!brush) return;
    mypaint_brush_unref((MyPaintBrush *)brush);
}

int adapter_brush_load_json(void *brush, const char *json) {
    if (!brush || !json) return 0;
    MyPaintBrush *b = (MyPaintBrush *)brush;
    mypaint_brush_from_defaults(b);
    return mypaint_brush_from_string(b, json) ? 1 : 0;
}

void adapter_brush_begin_stroke(void *brush) {
    if (!brush) return;
    MyPaintBrush *b = (MyPaintBrush *)brush;
    mypaint_brush_reset(b);
    mypaint_brush_new_stroke(b);
}

/* Vary two ordinary settings on the active brush, preserving dab spacing,
 * accumulated travel, pressure dynamics and the current atomic stroke. */
void adapter_brush_edge(void *brush, float hardness, float opacity) {
    if (!brush || !(hardness >= 0 && hardness <= 1 && opacity >= 0 && opacity <= 1)) return;
    mypaint_brush_set_base_value(brush, MYPAINT_BRUSH_SETTING_HARDNESS, hardness);
    mypaint_brush_set_base_value(brush, MYPAINT_BRUSH_SETTING_OPAQUE, opacity);
}

int adapter_brush_stroke_to(void *brush, void *surface,
                            float x, float y, float pressure,
                            float xtilt, float ytilt, double dtime) {
    if (!brush || !surface) return 0;
    return mypaint_brush_stroke_to((MyPaintBrush *)brush,
                                   (MyPaintSurface *)surface,
                                   x, y, pressure, xtilt, ytilt, dtime);
}

double adapter_brush_stroke_time(void *brush) {
    if (!brush) return 0.0;
    return mypaint_brush_get_total_stroke_painting_time((MyPaintBrush *)brush);
}

/* ------------------------------------------------------------------ */
/* Atomic surface operations                                           */
/* ------------------------------------------------------------------ */

void adapter_surface_begin_atomic(void *surface) {
    mypaint_surface_begin_atomic((MyPaintSurface *)surface);
}

void adapter_surface_end_atomic(void *surface, int *x, int *y, int *w, int *h) {
    MyPaintRectangle roi;
    roi.x = 0; roi.y = 0; roi.width = 0; roi.height = 0;
    mypaint_surface_end_atomic((MyPaintSurface *)surface, &roi);
    if (x) *x = roi.x;
    if (y) *y = roi.y;
    if (w) *w = roi.width;
    if (h) *h = roi.height;
}

/* Colourless tools. Read only from the active layer. A dab is computed from
 * the pre-dab pixels, so dragging in either direction has no scan-order bias. */
static uint16_t *pixel_at(FixedTiledMirror *m, int x, int y) {
    const int n = m->parent.tile_size;
    size_t tile = (size_t)(y / n) * m->tiles_width + x / n;
    return m->tile_buffer + 4 * ((tile * n + y % n) * n + x % n);
}

static int bounded(int x, int size) {
    return x < 0 ? 0 : x < size ? x : size - 1;
}

/* For directional mixing, sample the paint just behind the pen. Otherwise
 * use a separable Gaussian of radius 3 sigma. Work in premultiplied RGBA. */
int adapter_mix_dab(void *surface, double x, double y, double radius,
                    double opacity, double hardness, double sigma,
                    double dx, double dy, int lock) {
    FixedTiledMirror *m = surface;
    if (!m || !isfinite(x) || !isfinite(y) || !(radius >= 1 && radius <= 100)
        || !(opacity >= 0 && opacity <= 1) || !(hardness >= 0 && hardness <= 1)
        || !(sigma >= 0 && sigma <= 16) || !(hypot(dx,dy) <= radius + 1e-6))
        return 0;
    if (!opacity || x < -radius || x > m->width + radius ||
        y < -radius || y > m->height + radius) return 1;
    int l = bounded(floor(x-radius), m->width), r = bounded(ceil(x+radius), m->width);
    int t = bounded(floor(y-radius), m->height), b = bounded(ceil(y+radius), m->height);
    int w = r-l+1, h = b-t+1, k = (int)ceil(3*sigma);
    double weights[97], total = 0;
    for (int i=-k; i<=k; i++) {
        weights[i+k] = k ? exp(-0.5*i*i/(sigma*sigma)) : 1;
        total += weights[i+k];
    }
    for (int i=0; i<=2*k; i++) weights[i] /= total;
    double *tmp = calloc((size_t)w*(h+2*k)*4,sizeof(double));
    if (!tmp) return 0;
    for (int j=t-k; j<=b+k; j++) {
        int sy = bounded(j-(int)round(dy),m->height);
        for (int i=l; i<=r; i++) {
            double *q = tmp + 4*((j-t+k)*w+i-l);
            for (int a=-k; a<=k; a++) {
                uint16_t *p = pixel_at(m,bounded(i+a-(int)round(dx),m->width),sy);
                for (int c=0;c<4;c++) q[c] += weights[a+k]*p[c];
            }
        }
    }
    for (int j=t; j<=b; j++) for (int i=l; i<=r; i++) {
        double d = hypot(i+.5-x,j+.5-y)/radius;
        if (d>=1) continue;
        double f = d<=hardness ? 1 : (1-d)/(1-hardness);
        double amount = opacity*f*f*(3-2*f), colour[4]={0};
        for (int a=0; a<=2*k; a++) {
            double *q = tmp + 4*((j-t+a)*w+i-l);
            for (int c=0;c<4;c++) colour[c] += weights[a]*q[c];
        }
        uint16_t *p=pixel_at(m,i,j);
        if (lock && colour[3] < .5) continue;
        double scale = lock ? p[3]/colour[3] : 1;
        for (int c=0;c<(lock ? 3 : 4);c++)
            p[c]=(uint16_t)floor(.5+p[c]*(1-amount)+colour[c]*scale*amount);
    }
    free(tmp);
    return 1;
}
