"""
Procedural, tileable PBR texture generators (numpy only, no bpy).

Every generator returns a dict of float32 arrays shaped (n, n, 3), values 0..1:
    albedo  - sRGB base colour
    orm     - glTF packed map: R = occlusion (1), G = roughness, B = metallic   (linear)
    normal  - tangent-space normal map, OpenGL convention (+Y up), linear

All noise is built from integer-frequency plane waves, so every map tiles seamlessly.
"""
import numpy as np


def _grid(n):
    y, x = np.mgrid[0:n, 0:n].astype(np.float32) / n
    return x, y


def periodic_noise(n, octaves=5, seed=0, base=2, persistence=0.55, comps=6):
    """Fractal noise in 0..1 that tiles."""
    r = np.random.default_rng(seed)
    x, y = _grid(n)
    out = np.zeros((n, n), np.float32)
    amp = 1.0
    for o in range(octaves):
        f = base * (2 ** o)
        for _ in range(comps):
            fx = int(r.integers(-f, f + 1))
            fy = int(r.integers(-f, f + 1))
            if fx == 0 and fy == 0:
                fx = f
            out += amp * np.sin(2 * np.pi * (fx * x + fy * y) + r.uniform(0, 2 * np.pi))
        amp *= persistence
    out -= out.min()
    return out / max(out.max(), 1e-6)


def streaks(n, seed=0, f_lo=30, f_hi=150, comps=60):
    """Brushed-metal streaks that run along the U (horizontal) axis."""
    r = np.random.default_rng(seed)
    x, y = _grid(n)
    out = np.zeros((n, n), np.float32)
    for _ in range(comps):
        f = int(r.integers(f_lo, f_hi))
        tilt = int(r.integers(-1, 2))
        out += r.uniform(0.3, 1.0) * np.sin(2 * np.pi * (f * y + tilt * x) + r.uniform(0, 2 * np.pi))
    out -= out.min()
    return out / max(out.max(), 1e-6)


def scratches(n, seed=0, count=50, length=(40, 160)):
    """Thin random light scratches, 0..1, wrapped so they tile."""
    r = np.random.default_rng(seed)
    out = np.zeros((n, n), np.float32)
    for _ in range(count):
        x0, y0 = r.uniform(0, n, 2)
        ang = r.uniform(-0.35, 0.35) + (np.pi / 2 if r.random() < 0.25 else 0.0)
        ln = int(r.integers(*length))
        t = np.arange(ln)
        xs = ((x0 + t * np.cos(ang)) % n).astype(int)
        ys = ((y0 + t * np.sin(ang)) % n).astype(int)
        out[ys, xs] = r.uniform(0.5, 1.0)
    # 1px blur so they read as lines, not dust
    out = (out + np.roll(out, 1, 0) * 0.5 + np.roll(out, -1, 0) * 0.5) / 2.0
    return np.clip(out, 0, 1)


def stipple(n, cells=64, seed=0, radius=(0.28, 0.46)):
    """Round raised dots on a jittered grid (grip texture), height 0..1."""
    r = np.random.default_rng(seed)
    rad = r.uniform(radius[0], radius[1], (cells, cells)).astype(np.float32)
    x, y = _grid(n)
    cx = np.floor(x * cells).astype(int) % cells
    cy = np.floor(y * cells).astype(int) % cells
    fx = (x * cells) % 1.0 - 0.5
    fy = (y * cells) % 1.0 - 0.5
    d = np.sqrt(fx * fx + fy * fy) / rad[cy, cx]
    return np.clip(1.0 - d * d, 0.0, 1.0)


def knit_height(n, stitches=24):
    """Stockinette: columns of overlapping V's. Height 0..1."""
    x, y = _grid(n)
    fx = (x * stitches) % 1.0
    fy = (y * stitches) % 1.0
    w = 0.13
    left = 0.5 - 0.42 * fy          # V pointing down: legs converge at the bottom
    right = 0.5 + 0.42 * fy
    h = np.exp(-((fx - left) / w) ** 2) + np.exp(-((fx - right) / w) ** 2)
    # neighbouring row's legs peek in below, so the V's overlap like real yarn
    fy2 = fy + 1.0
    h2 = np.exp(-((fx - (0.5 - 0.42 * fy2)) / w) ** 2) + np.exp(-((fx - (0.5 + 0.42 * fy2)) / w) ** 2)
    out = np.clip(h + 0.6 * h2, 0, 1.2)
    return np.clip(out / 1.2, 0, 1)


def normal_from_height(h, strength=2.0):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
    nx, ny = -dx * strength * 8.0, -dy * strength * 8.0
    nz = np.ones_like(h)
    ln = np.sqrt(nx * nx + ny * ny + nz * nz)
    return np.stack([nx / ln, ny / ln, nz / ln], -1) * 0.5 + 0.5


def _pack(albedo, rough, metal):
    rough = np.clip(rough, 0.04, 1.0)
    orm = np.stack([np.ones_like(rough), rough, np.clip(metal, 0, 1) * np.ones_like(rough)], -1)
    return orm.astype(np.float32)


def _tint(base, variation, amount=0.10):
    base = np.array(base, np.float32)
    return np.clip(base[None, None, :] * (1.0 - amount / 2 + amount * variation[..., None]), 0, 1)


# --------------------------------------------------------------------------
# material recipes
# --------------------------------------------------------------------------
def brushed_steel(n=512, seed=1, base=(0.76, 0.78, 0.88)):
    s = streaks(n, seed)
    fine = periodic_noise(n, 5, seed + 1)
    sc = scratches(n, seed + 2)
    height = 0.45 * s + 0.2 * fine + 0.6 * sc
    albedo = _tint(base, 0.6 * fine + 0.4 * s, 0.14)
    albedo = np.clip(albedo + sc[..., None] * 0.10, 0, 1)
    rough = 0.24 + 0.16 * s + 0.22 * sc + 0.06 * fine
    return dict(albedo=albedo, orm=_pack(albedo, rough, 0.94 - 0.1 * sc), normal=normal_from_height(height, 0.9))


def dark_anodized(n=256, seed=3, base=(0.15, 0.15, 0.21)):
    s = streaks(n, seed, 20, 90, 40)
    fine = periodic_noise(n, 4, seed + 1)
    height = 0.4 * s + 0.2 * fine
    albedo = _tint(base, fine, 0.18)
    return dict(albedo=albedo, orm=_pack(albedo, 0.34 + 0.12 * s, 0.85), normal=normal_from_height(height, 0.6))


def lav_anodized(n=256, seed=4):
    return dark_anodized(n, seed, base=(0.60, 0.64, 0.97))


def polymer(n=256, seed=5, base=(0.12, 0.12, 0.16)):
    st = stipple(n, 96, seed, (0.18, 0.34))
    fine = periodic_noise(n, 5, seed + 1)
    height = 0.7 * st + 0.3 * fine
    albedo = _tint(base, fine, 0.25)
    return dict(albedo=albedo, orm=_pack(albedo, 0.58 + 0.22 * (1 - st) * fine, 0.0), normal=normal_from_height(height, 1.6))


def rubber_grip(n=256, seed=6, base=(0.95, 0.72, 0.88)):
    st = stipple(n, 40, seed, (0.30, 0.46))
    fine = periodic_noise(n, 4, seed + 1)
    height = 0.85 * st + 0.15 * fine
    albedo = _tint(base, fine, 0.10)
    albedo = albedo * (0.82 + 0.18 * st[..., None])        # dots slightly lighter
    return dict(albedo=np.clip(albedo, 0, 1), orm=_pack(albedo, 0.78 + 0.15 * (1 - st), 0.0), normal=normal_from_height(height, 2.4))


def knit(n=512, seed=7, base=(0.96, 0.73, 0.88), stitches=24):
    k = knit_height(n, stitches)
    fuzz = periodic_noise(n, 6, seed, base=8, persistence=0.7)
    height = 0.8 * k + 0.2 * fuzz
    shade = 0.78 + 0.22 * k                                  # crevices between stitches go darker
    albedo = np.clip(_tint(base, fuzz, 0.12) * shade[..., None], 0, 1)
    return dict(albedo=albedo, orm=_pack(albedo, 0.92 + 0.08 * fuzz, 0.0), normal=normal_from_height(height, 2.6))


def skin(n=256, seed=8, base=(0.97, 0.83, 0.79)):
    pores = periodic_noise(n, 6, seed, base=6, persistence=0.7)
    blush = periodic_noise(n, 2, seed + 1)
    albedo = _tint(base, blush, 0.06)
    albedo[..., 1] *= 0.98 + 0.02 * blush
    return dict(albedo=albedo, orm=_pack(albedo, 0.5 + 0.2 * pores, 0.0), normal=normal_from_height(pores, 0.35))
