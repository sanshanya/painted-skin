// A write-only libmypaint surface. Record brush footprints, never canvas pixels.
#include <mypaint-surface.h>
#include <stdint.h>
#include <stdlib.h>

typedef struct {
    MyPaintSurface api;
    float (*items)[12];
    size_t count, capacity;
    int failed;
} Tap;

static void reject_pickup(MyPaintSurface *s, float x, float y, float radius,
                          float *r, float *g, float *b, float *a) {
    (void)x; (void)y; (void)radius;
    *r = *g = *b = *a = 0;
    ((Tap *)s)->failed = 1;
}

static int record(MyPaintSurface *s, float x, float y, float radius,
                  float r, float g, float b, float opacity, float hardness,
                  float alpha, float ratio, float angle, float lock, float colorize) {
    Tap *t = (Tap *)s;
    if (colorize != 0 || (lock != 0 && lock != 1)) t->failed = 1;
    if (t->failed || radius < 0.1f || opacity <= 0 || hardness <= 0) return 0;
    if (t->count == t->capacity) {
        size_t n = t->capacity ? t->capacity * 2 : 256;
        void *p = realloc(t->items, n * sizeof(*t->items));
        if (!p) { t->failed = 1; return 0; }
        t->items = p;
        t->capacity = n;
    }
    float *v = t->items[t->count++];
    v[0] = x; v[1] = y; v[2] = radius; v[3] = hardness;
    v[4] = r; v[5] = g; v[6] = b; v[7] = opacity;
    v[8] = alpha; v[9] = ratio; v[10] = angle; v[11] = lock;
    return 1;
}

Tap *tap_new(void) {
    Tap *t = calloc(1, sizeof(Tap));
    if (t) {
        t->api.draw_dab = record;
        t->api.get_color = reject_pickup;
    }
    return t;
}

const float *tap_take(Tap *t, size_t *n) {
    *n = t->count;
    t->count = 0;
    static const float empty = 0;
    return t->failed ? NULL : (t->items ? (const float *)t->items : &empty);
}

void tap_free(Tap *t) {
    free(t->items);
    free(t);
}

// Pass the existing adapter entry point so a brush never crosses library builds.
typedef int (*StrokeTo)(void *, void *, float, float, float, float, float, double);

void tap_submit(Tap *surface, void *brush, StrokeTo stroke_to,
                const double samples[][4], size_t n) {
    for (size_t i = 0; i < n; ++i) {
        const double *p = samples[i];
        double dt = i ? (p[3] - samples[i-1][3]) / 1000.0 : 0.016;
        stroke_to(brush, surface, p[0], p[1], p[2], 0, 0, dt < 0.001 ? 0.001 : dt);
        if (surface->failed) return;
    }
}
