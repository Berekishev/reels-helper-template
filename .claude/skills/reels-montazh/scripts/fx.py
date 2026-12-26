"""9 эффектов с самим кадром для montazh.py. Автор: Meiram (github.com/Berekishev)."""
import math
import cv2, numpy as np
from PIL import Image, ImageDraw

W, H, FPS = 1080, 1920, 30
def cl(x, a=0.0, b=1.0): return max(a, min(b, x))
def eo(x): x = cl(x); return 1 - (1 - x) ** 3
def eio(x): x = cl(x); return x * x * (3 - 2 * x)
def spring(t, w=13.0, z=.6):
    if t <= 0: return 0.0
    q = w * math.sqrt(1 - z * z); return 1 - math.exp(-z * w * t) * (math.cos(q * t) + z * w / q * math.sin(q * t))
def blur(a, s): return cv2.GaussianBlur(a, (0, 0), s)
def soft(a, s):                                               # широкое размытие в четверть размера
    h, w = a.shape[:2]; return cv2.resize(blur(cv2.resize(a, (w // 4, h // 4), interpolation=cv2.INTER_AREA), max(.5, s / 4)), (w, h))
def aff(a, sx, tx, ty, mode=cv2.BORDER_REFLECT): return cv2.warpAffine(a, np.float32([[sx, 0, tx], [0, sx, ty]]), (W, H), flags=cv2.INTER_LINEAR, borderMode=mode)
def zoom(a, s, cx, cy): return aff(a, s, cx - s * cx, cy - s * cy)
def mix(a, b, k): k = k[..., None] if np.ndim(k) == 2 else k; return a * (1 - k) + b * k
def face(m):
    """Центр лица, его ширина и макушка по силуэту."""
    b = m > .5; rows = np.where(b.any(1))[0]
    if not len(rows): return W / 2, H * .36, 320.0, H * .25
    top = int(rows[0]); ys = range(top, min(H, top + 700), 4); wd = np.array([b[y].sum() for y in ys], np.float32)
    h = cl(float(np.median(wd[20:65])) if len(wd) > 65 else float(wd.max()), 140, 700)
    cx = [np.where(b[y])[0].mean() for y in ys if top + 60 <= y <= top + 1.2 * h and b[y].any()]
    return float(np.median(cx)) if cx else W / 2, top + .8 * h, .85 * h, float(top)
def rrmask(x0, y0, x1, y1, r): m = Image.new("L", (W, H)); ImageDraw.Draw(m).rounded_rectangle((x0, y0, x1, y1), r, fill=255); return m
def nobody(f, m, bg): return mix(f, bg, blur(cv2.dilate(m, np.ones((21, 21), np.uint8)), 6))

# fx(f кадр uint8, m маска 0..1, u секунды от начала, d длина, o настройки, st память эффекта, X среда) -> кадр

def dust(f, m, u, d, o, st, X):
    f = f.astype(np.float32); bg = nobody(f, m, X.plate())
    if "th" not in st: R = np.random.default_rng(3); g = cv2.resize(R.random((80, 45)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC) * .55 - .1 * np.linspace(0, 1, W, dtype=np.float32); st["th"] = (g - g.min()) / (g.max() - g.min()); st["j"] = R.random((H, W)).astype(np.float32)
    b = d * .35; p = 1.15 * (eio(u / (d * .55)) if u < d - b else eio((d - u) / b)); th = st["th"]; gone = np.clip((p - th) / .12, 0, 1); e = eio(min(u, d - u) / .4); bg = mix(bg, soft(bg, 9), np.float32(e)); r = mix(mix(f, bg, m * gone), bg, (1 - m) * e); ys, xs = np.nonzero((m[::2, ::2] > .5) & (gone[::2, ::2] > 0)); ys, xs = ys * 2, xs * 2
    if len(xs):
        j = st["j"][ys, xs]; t = (p - th[ys, xs]).clip(0) * d; X2 = (xs + (420 + 520 * j) * t ** 1.3 + 40 * np.sin(ys * .02 + j * 6) * t).astype(int); Y2 = (ys - (420 - 260 * j) * t ** 1.2 + 30 * np.cos(xs * .03 + j * 5) * t).astype(int); ok = (X2 >= 0) & (X2 < W - 2) & (Y2 >= 0) & (Y2 < H - 2); X2, Y2, t, j = X2[ok], Y2[ok], t[ok], j[ok]; c = (f[ys[ok], xs[ok]] * .35 + np.float32(o.get("color", [255, 214, 160])) * .65) * (1.25 - .25 * t.clip(0, 1)[:, None]); a = (1 - t / 1.1).clip(0, 1) * (.55 + .45 * j); L = np.zeros((H * W, 3), np.float32); A = np.zeros(H * W, np.float32)
        for q in (0, 1, W, W + 1):
            n = Y2 * W + X2 + q; A += np.bincount(n, a, H * W).astype(np.float32)
            for i in range(3): L[:, i] += np.bincount(n, c[:, i] * a, H * W).astype(np.float32)
        A = A.reshape(H, W); r = mix(r, L.reshape(H, W, 3) / np.maximum(A, 1e-3)[..., None], np.clip(A, 0, 1))
    return r
def lidar(f, m, u, d, o, st, X):
    k = 5; w, h = W // k, H // k; b = soft(m, 18); D = cv2.resize(np.clip(.12 + .12 * np.linspace(0, 1, H, dtype=np.float32)[:, None] + .62 * b + .1 * soft(b, 60), 0, 1), (w, h), interpolation=cv2.INTER_AREA); s = cv2.resize(f, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32); yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); x, y = xx * k - W / 2, yy * k - H / 2; Z = (1 - D) * 2200 + 900 - cv2.resize(m, (w, h)) * 120; a = math.radians(o.get("angle", 38)) * eio(min(u, d - u) / d * 2); c, n = math.cos(a), math.sin(a)
    Z2 = -x * n + (Z - 1500) * c + 1500; q = Z2.clip(200) / Z; px = ((x * c + (Z - 1500) * n) / q + W / 2).ravel(); py = ((y - 140 * n) / q + H / 2).ravel(); od = np.argsort(-Z2.ravel()); od = od[(px[od] > 1) & (px[od] < W - 3) & (py[od] > 1) & (py[od] < H - 3)]; X2, Y2 = px[od].astype(int), py[od].astype(int); col = np.clip(s.reshape(-1, 3)[od] * (1.7 + .8 * D.ravel()[od][:, None]) + 35, 0, 255); r = np.empty((H, W, 3), np.float32); r[:] = (10, 12, 16)
    for i in range(9): r[Y2 + i // 3, X2 + i % 3] = col
    r += soft(r, 6) * .35; r += np.exp(-((np.arange(H) - (u / d * 1.6 * H % (H + 200) - 100)) / 18) ** 2)[:, None, None] * np.float32([21, 42, 90]); return mix(f, r, np.float32(eio(u / .32) * eio((d - u) / .32)))
def clones(f, m, u, d, o, st, X):
    r = f.astype(np.float32); cx = face(m)[0]
    for s, lag, sc, dx, t0 in ((-1, 6, .88, 300, .02), (1, 12, .88, 300, .02), (-1, 12, .74, 520, .12), (1, 6, .74, 520, .12)):
        k = spring(u - t0, 14, .55) * eio((d - u) / .38)
        if k > .01: F, M = X.past(lag); q = 1 - (1 - sc) * k; tx, ty = cx - q * cx + s * dx * k, H - q * H; A = aff(M, q, tx, ty, cv2.BORDER_CONSTANT) * (1 - m) * (.92 if sc > .8 else .8); r = mix(r * (1 - .25 * soft(A, 30)[..., None]), aff(F.astype(np.float32), q, tx, ty) * .9 + np.float32([20, 21, 23]), A)
    return r
def droste(f, m, u, d, o, st, X):
    if "P" not in st:
        x, _, _, top = face(m); st["P"] = o.get("to") or [min(W - 40, x + 440), max(420, top - 100)]; k = np.asarray(rrmask(0, 0, W - 1, H - 1, 70), np.float32) / 255; st["c"] = cv2.warpAffine(k, np.float32([[.95, 0, W * .025], [0, .97, H * .015]]), (W, H)); st["r"] = k
    px, py = st["P"]; z = o.get("scale", .3); a, p = (spring(u, 12, .6), 0) if u < .4 else (1, eio((u - .4) / max(.1, d - .78))) if u < d - .38 else (eio((d - u) / .38), 0); f = f.astype(np.float32); s, ze, r, n = (1 / z) ** p, z * max(a, 1e-3), None, 0
    while s >= .015 and n < 12:
        g = zoom(f, s, px, py) if n == 0 else aff(f, s, px - s * px, py - s * py)
        if n == 0: r = g
        else: K, C = (aff(st[q], s, px - s * px, py - s * py, cv2.BORDER_CONSTANT) for q in "rc"); r = mix(mix(r * (1 - .5 * np.roll(soft(K, 12 + 40 * s), int(24 * s) + 1, 0)[..., None]), 252, K), g, C)
        s *= ze; n += 1
    return r
def blueprint(f, m, u, d, o, st, X):
    g = cv2.bilateralFilter(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY), 9, 40, 9); e = blur(cv2.Canny(g, 40, 110).astype(np.float32) / 255, .7) * 1.4 + blur(cv2.dilate(cv2.Canny((m * 255).astype(np.uint8), 60, 160), np.ones((5, 5), np.uint8)).astype(np.float32) / 255, 1) * 1.2
    if "g" not in st: q = np.zeros((H, W), np.float32); q[::12] = q[:, ::12] = .07; q[::60] = q[:, ::60] = .22; st["g"] = q; st["f"] = face(m)
    B = np.float32(o.get("color", [28, 78, 196])); r = mix(mix(np.broadcast_to(B, (H, W, 3)), 235, st["g"]), B + 10, .25 * m); im = Image.fromarray(mix(r, np.float32([245, 248, 255]), np.clip(e, 0, 1)).clip(0, 255).astype(np.uint8)); D = ImageDraw.Draw(im); x, y, w, top = st["f"]; c = (245, 248, 255); hw = min(w * .6, 230); x = cl(x, 260, 700)
    D.line((x - hw, top - 40, x + hw, top - 40), c, 3); X1 = x + hw + 60
    for q in (x - hw, x + hw): D.line((q, top - 58, q, top - 22), c, 3)
    D.text((x, top - 74), o.get("width_label", "340 мм"), c, X.font("mono", 34), "ms"); D.line((X1, top, X1, top + 320), c, 3); D.text((X1 + 32, top + 160), o.get("height_label", "H 230"), c, X.font("mono", 30), "lm")
    for q in (top, top + 320): D.line((X1 - 18, q, X1 + 18, q), c, 3)
    D.text((120, 1560), o.get("stamp", "ЛИСТ 01 · М 1:10"), c, X.font("mono", 30)); k = (eio(u / (d * .42)) if u < d * .68 else eio((d - u) / (d * .32))) * (H + 40) - 20; yy = np.arange(H, dtype=np.float32)[:, None]; return mix(f, np.asarray(im, np.float32), np.clip((k - yy) / 6, 0, 1) * np.ones((1, W), np.float32)) + (np.exp(-((yy - k) / 10) ** 2) * .9)[..., None] * np.float32([140, 190, 255])
def freeze(f, m, u, d, o, st, X):
    f = f.astype(np.float32)
    if "f" not in st: st.update(f=f, m=m, c=face(m), b=nobody(f, m, X.plate()))
    x, y = st["c"][:2]; e = eo(u / .5) * eio((d - u) / .3); k = eio(u / d) * 2 - 1; b = st["b"]; b = b * (1 - .55 * e) + b.mean(2, keepdims=True) * .55 * e; b = soft(b * (1 - .12 * e) + 30 * e, 1 + 7 * e); s, q = 1 + .05 * e, 1 + .16 * e; tx, ty = x - q * x + 35 * e * k, y - q * y + 30 * e; A = aff(st["m"], q, tx, ty, cv2.BORDER_CONSTANT); r = aff(b, s, x - s * x - 20 * e * k, y - s * y) * (1 - .35 * e * soft(A, 22)[..., None])
    r = mix(mix(r, 255, np.clip(cv2.dilate(A, np.ones((9, 9), np.uint8)) - A, 0, 1) * e), aff(st["f"], q, tx, ty), A); return mix(r, f, np.float32(max(eio((u - d + .3) / .3), 1 - eio(u / .08))))
def circle(f, m, u, d, o, st, X):
    if "c" not in st: st["c"] = face(m); yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); st["q"] = np.hypot(xx - st["c"][0], yy - st["c"][1] - 40); x, y = (int(v) for v in st["c"][:2]); st["g"] = f[max(0, y - 200):y + 200, max(0, x - 200):x + 200].reshape(-1, 3).mean(0)
    x, y = st["c"][:2]; k = spring(u, 13, .62) if u < d - .38 else eio((d - u) / .38); R = 1900 + (o.get("radius", 360) - 1900) * k; q = st["q"] - R; t = q.clip(0); hal = np.exp(-t / 90) * .55 * k; bg = mix(np.broadcast_to(np.float32(o.get("bg", [244, 241, 236])), (H, W, 3)), np.float32(st["g"]), hal) * (1 - np.exp(-t / 40) * .25 * k)[..., None]; r = mix(bg, zoom(f.astype(np.float32), 1 - .3 * k, x, y + 40), np.clip(.5 - q / 1.6, 0, 1)); return mix(r, 255, np.clip(1 - np.abs(q - 6) / 6, 0, 1) * min(1, k * 3))
def slices(f, m, u, d, o, st, X):
    n = int(o.get("bands", 7)); r = np.empty((H, W, 3), np.uint8); r[:] = o.get("bg", [246, 244, 240]); h = H / n
    for i in range(n):
        a, b = int(i * h), int((i + 1) * h); q = lambda t: eio((t - i * .045) / .38) * eio((d - t - (n - 1 - i) * .03) / .34) * (1 if i % 2 else -1) * (180 + 40 * (i % 3)); s = int(round(q(u))); v = min(60, abs(q(u) - q(u - 1 / FPS))); g = f[a:b]; g = cv2.blur(g, (int(v) | 1, 1)) if v > 4 else g; e = abs(s) // 40; x0, x1 = max(0, s), min(W, W + s); r[a + e:b - e, x0:x1] = g[e:b - a - e, x0 - s:x1 - s]
    return r
def wave(f, m, u, d, o, st, X):
    if "c" not in st: st["c"] = face(m); yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); st["x"], st["y"] = xx, yy; st["q"] = np.hypot(xx - st["c"][0], yy - st["c"][1]) + 1e-3
    x, y = st["c"][:2]; q = st["q"]; D = np.zeros_like(q); A = o.get("amp", 34)
    for t, a in ((u, A), (u - .16, A * .6)):
        if t > 0: v = (q - eo(t / .9) * 1900) / 70; D += a * (1 - cl(t / .95)) ** 1.4 * np.sin(v * 2.2) * np.exp(-v * v)
    nx, ny = (st["x"] - x) / q, (st["y"] - y) / q; k = np.clip(np.abs(D) / 30, 0, 1); f = f.astype(np.float32); r = cv2.remap(f, st["x"] - nx * D, st["y"] - ny * D, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT); r[..., 0] = mix(r[..., 0, None], cv2.remap(f[..., 0], st["x"] - nx * (D - 4 * k), st["y"] - ny * (D - 4 * k), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)[..., None], k)[..., 0]; return zoom(r + 30 * k[..., None], 1 + .025 * math.sin(math.pi * cl(u / .35)), x, y)

FX = dict(dust=dust, lidar=lidar, clones=clones, droste=droste, blueprint=blueprint, freeze=freeze, circle=circle, slice=slices, wave=wave)
NOMASK = {"slice"}                                          # этому маска человека не нужна
def run(e, f, m, t, X): return np.clip(FX[e["fx"]](f, m, t - e["start"], e["end"] - e["start"], e, X.state.setdefault(id(e), {}), X) + .5, 0, 255).astype(np.uint8)
