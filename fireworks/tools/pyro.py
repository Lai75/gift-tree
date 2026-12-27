"""烟花、镜头光晕、色调和声音, 各个视频共用。"""
import math, wave
import numpy as np, cv2
from numba import njit
from scipy.signal import butter, sosfilt, fftconvolve
rng = np.random.default_rng(21)
smooth = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((x - a) / (b - a), 0, 1))
def fbm(n, seed, beta=1.75):
    r = np.random.default_rng(seed); f = np.hypot(np.fft.fftfreq(n)[:, None], np.fft.rfftfreq(n)[None]); f[0, 0] = 1
    a = np.fft.irfft2(np.fft.rfft2(r.normal(size=(n, n))) / f ** beta, (n, n)); a -= a.mean(); return (a / a.std()).astype(np.float32)
# ---------- 烟花: 每颗星和它掉下的火星 ----------
C = dict(red=(1, .13, .09), gold=(1, .46, .12), green=(.18, 1, .28), blue=(.16, .32, 1), white=(1, .86, .72), violet=(.62, .22, 1), char=(1, .34, .07), pink=(1, .25, .42))
D = 235.
class Shell:
    def __init__(s, t, x, z, kind, c, c2=None, size=1., y=D):
        s.t, s.kind, s.size = t, kind, size; s.o = np.array([x, y, z], float); s.c = np.array(C[c]); n = {'peony': 260, 'mum': 230, 'willow': 190, 'palm': 16, 'crackle': 200, 'ring': 60}[kind]
        i = np.arange(n); u = 1 - 2 * (i + .5) / n; th = i * 2.39996 + rng.normal(0, .09, n); q = np.sqrt(1 - u * u); d = np.stack([np.cos(th) * q, np.sin(th) * q, u], 1)
        if kind == 'ring': a = i / n * 2 * np.pi; d = np.stack([np.cos(a), np.sin(a) * .55, np.sin(a) * .8], 1)
        d += rng.normal(0, .035, d.shape); s.k = {'willow': 1.15, 'palm': 1.1}.get(kind, 1.65); R = {'peony': 62, 'mum': 70, 'willow': 64, 'palm': 66, 'crackle': 58, 'ring': 78}[kind] * size
        s.v = d * R * s.k * rng.normal(1, .05 if kind != 'willow' else .16, (n, 1)) + rng.normal(0, 2.5, 3)
        s.life = {'peony': 2.0, 'mum': 2.6, 'willow': 5.2, 'palm': 3.2, 'crackle': 1.8, 'ring': 1.9}[kind] * rng.normal(1, .09, n); s.col = np.tile(s.c, (n, 1))
        if c2: k = max(1, n // 3); s.v[::3] *= .5; s.col[::3] = C[c2]
        s.pw = {'peony': 34, 'mum': 26, 'willow': 12, 'palm': 46, 'crackle': 24, 'ring': 34}[kind] * size
        s.tail = {'peony': (0, 0), 'mum': (.55, 36), 'willow': (1.7, 60), 'palm': (.95, 260), 'crackle': (.3, 12), 'ring': (0, 0)}[kind]  # 火星寿命, 每秒数量
        # 火星: 发射时间、来自哪颗星、扰动
        m_ = int(s.tail[1] * s.life.max()); s.eid = np.tile(np.arange(n), m_); s.et = rng.uniform(.04, 1, n * m_) ** .85 * s.life[s.eid]; s.ev = rng.normal(0, 1.7 if kind != 'palm' else 3.2, (n * m_, 3)); s.el = s.tail[0] * rng.exponential(1, n * m_).clip(.15, 3); s.es = rng.random(n * m_)
        s.wind = np.array([2.6, 0, 0]); s.end = s.life.max() + s.tail[0] * 3 + 1.2; s.launch = 1.9; s.ground = np.array([x * .93 + rng.uniform(-6, 6), y, -4.])
        s.pop = s.life + rng.uniform(.1, .9, n); s.pp = rng.normal(0, 1, (n, 14, 3)) * 13
    def pos(s, t, v, o, g=9.8):
        t = np.asarray(t)[:, None]; e = (1 - np.exp(-s.k * t)) / s.k; w = t - e; p = o + v * e + s.wind * w; p[:, 2] -= (g / s.k * w)[:, 0]; return p
    def light(s, t):
        """总光通量, 用来照亮楼、人和烟"""
        a = t - s.t; 
        if a < 0: return np.zeros(3)
        base = s.pw * len(s.life) / 230 * (np.exp(-a * 1.3) * np.clip(1 - a / s.life.mean(), 0, 1) ** .5 + 2.2 * math.exp(-a * 14)) + (s.tail[1] > 30) * 5 * math.exp(-a / 1.6)
        return (s.col.mean(0) * .8 + .2 * np.array([1, .8, .6])) * base / 34
    def emit(s, t, dt, out):
        a = t - s.t
        if -s.launch < a < 0:   # 升空: 微弱的火星尾
            u = (a + s.launch) / s.launch; f = lambda q: s.ground + (s.o - s.ground) * np.stack([q, q, 1 - (1 - np.clip(q, 0, 1)) ** 2.1], -1) + np.stack([np.sin(q * 19) * .5, 0 * q, 0 * q], -1)
            q0 = u - rng.exponential(.035, 90); q0 = q0[q0 > 0]; p = f(q0); out.append((p, p - [0, 0, .5], np.tile(np.array(C['char']) * 1.1, (len(p), 1)) * rng.uniform(.1, 1, (len(p), 1)) ** 2))
            p = f(np.array([u])); out.append((p, f(np.array([u - dt / s.launch])), np.array([[3.5, 2.2, 1.1]]) * (1 if u < .93 else .25))); return
        if a < 0 or a > s.end: return
        al = a < s.life
        if al.any():
            n = al.sum(); A = np.full(n, a); p = s.pos(A, s.v[al], s.o); q = s.pos(np.maximum(A - dt, 0), s.v[al], s.o); r = a / s.life[al]
            b = s.pw * (1 - smooth(.62, 1, r)) * (1 + 3 * math.exp(-a * 9)) * rng.uniform(.75, 1.2, n)
            if s.kind in ('willow', 'mum'): b *= .35 + .65 * np.exp(-a * .9)
            c = s.col[al] + np.array([1, .7, .45]) * .5 * math.exp(-a * 5); out.append((p, q, c * b[:, None]))
        if s.tail[1]:
            w = (s.et < a) & (a - s.et < s.el * 3.2)
            if w.any():
                i, te, tl = s.eid[w], s.et[w], (a - s.et[w]); v0 = s.v[i] * np.exp(-s.k * te)[:, None] * .22 + s.ev[w]; k2 = 2.6
                e = ((1 - np.exp(-k2 * tl)) / k2)[:, None]; P0 = s.pos(te, s.v[i], s.o); f = lambda e_, tl_: P0 + v0 * e_ + np.stack([1.2 * tl_, 0 * tl_, -2.3 * (tl_ - e_[:, 0])], 1)
                p = f(e, tl); t0 = np.maximum(tl - dt, 0); q = f(((1 - np.exp(-k2 * t0)) / k2)[:, None], t0)
                b = np.exp(-tl / s.el[w]) * (1 - smooth(.5, 1, te / s.life[i]) * .5) * rng.uniform(0, 1, len(tl)) ** 2.2 * {'willow': 4.2, 'mum': 3.4, 'palm': 5, 'crackle': 3}[s.kind]
                hot = np.exp(-tl / s.el[w] * 1.4)[:, None]; out.append((p, q, (np.array(C['gold']) * hot + np.array(C['char']) * (1 - hot)) * b[:, None]))
        if s.kind == 'crackle':
            w = (a > s.pop) & (a < s.pop + .16)
            if w.any():
                g = s.pos(np.minimum(s.pop[w], 9), s.v[w], s.o); d = (a - s.pop[w])[:, None, None]; p = (g[:, None] + s.pp[w] * d).reshape(-1, 3); q = (g[:, None] + s.pp[w] * np.maximum(d - dt, 0)).reshape(-1, 3)
                out.append((p, q, np.tile(np.array([26, 20, 12.]) * rng.uniform(.2, 1, (len(p), 1)) * np.repeat(np.exp(-d[:, 0] * 14), 14, 0), 1)))
@njit(fastmath=True, cache=True)
def splat(img, x0, y0, x1, y1, c, sig):
    H_, W_ = img.shape[:2]; r = int(sig * 3) + 1
    for i in range(len(x0)):
        l = math.hypot(x1[i] - x0[i], y1[i] - y0[i]); n = int(l / .7) + 1
        for j in range(n):
            f = (j + .5) / n; x = x0[i] + (x1[i] - x0[i]) * f; y = y0[i] + (y1[i] - y0[i]) * f; a = int(x); b = int(y)
            if a < r or b < r or a >= W_ - r - 1 or b >= H_ - r - 1: continue
            for v in range(b - r, b + r + 1):
                for u in range(a - r, a + r + 1):
                    w = math.exp(-((u + .5 - x) ** 2 + (v + .5 - y) ** 2) / (2 * sig * sig)) / n
                    for k in range(3): img[v, u, k] += c[i, k] * w
def bloom(im):
    o = im * .80; b = im
    for w, n in ((.085, 1), (.05, 2), (.03, 3), (.02, 4), (.012, 5)):
        b = cv2.GaussianBlur(cv2.resize(b, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), (0, 0), 1.7); o = o + w * cv2.resize(b, (im.shape[1], im.shape[0]), interpolation=cv2.INTER_LINEAR)
    return o
def tone(x, knee=0.):
    """接近手机的曲线: 高光先变浅再过曝"""
    pk = x.max(2, keepdims=True); over = np.clip((np.log2(pk + 1e-6) - knee) / 4.5, 0, 1); x = x * (1 - over * .55) + pk * over * .55
    y = (x * (2.51 * x + .03)) / (x * (2.43 * x + .59) + .14); return np.clip(y, 0, 1) ** (1 / 2.2)

# ---------- 声音 ----------
def audio(path, show, DUR, dist_of=lambda s: np.linalg.norm(s.o) / 343, spread=60, river=True):
    sr = 48000; n = int((DUR + .1) * sr); r = np.random.default_rng(9); t = np.arange(n) / sr; out = np.zeros((n, 2)); dry = np.zeros((n, 2))
    bp = lambda x, a, b, k=2: sosfilt(butter(k, [a, b], 'band', fs=sr, output='sos'), x); lp = lambda x, a, k=2: sosfilt(butter(k, a, fs=sr, output='sos'), x); hp = lambda x, a: sosfilt(butter(2, a, 'high', fs=sr, output='sos'), x)
    def put(x, at, pan, g):
        pan = min(1, max(-1, pan))
        i = int(at * sr)
        if i >= n or i < 0: return
        x = x[:n - i] * g; dry[i:i + len(x), 0] += x * math.sqrt(.5 - pan * .35); dry[i:i + len(x), 1] += x * math.sqrt(.5 + pan * .35)
    for s in show:
        dist = dist_of(s); pan = s.o[0] / spread; m = int(2.6 * sr); tt = np.arange(m) / sr; w = r.normal(size=m)
        crack = hp(w, 900) * np.exp(-tt * 55) * .5; body = lp(w, 240) * np.exp(-tt * 5.5) * 3.2; thump = np.sin(2 * np.pi * (34 * tt + 46 * (1 - np.exp(-tt * 13)) / 13)) * np.exp(-tt * 6) * 1.15
        put(crack + body + thump, s.t + dist, pan, .62 * s.size)
        m = int(.5 * sr); tt = np.arange(m) / sr; put(lp(r.normal(size=m), 170) * np.exp(-tt * 14) * 3, s.t - s.launch + .68, pan, .30)   # 发射的闷响
        m = int(1.5 * sr); tt = np.arange(m) / sr; put(np.sin(2 * np.pi * np.cumsum(1500 + 700 * tt / 1.5 + 60 * np.sin(tt * 50)) / sr) * np.sin(np.pi * tt / 1.5) ** 2, s.t - 1.55 + dist, pan, .012)
        if s.kind in ('crackle', 'willow'):
            for _ in range(170 if s.kind == 'crackle' else 60):
                m = int(.03 * sr); put(hp(r.normal(size=m), 1800) * np.exp(-np.arange(m) / sr * 260), s.t + dist + (r.normal(2.35, .3) if s.kind == 'crackle' else r.uniform(1, 4.5)), pan + r.normal(0, .3), r.uniform(.02, .16) * (1 if s.kind == 'crackle' else .4))
    ir_n = int(3.2 * sr); it = np.arange(ir_n) / sr
    for c in (0, 1):   # 隔江楼群的回声
        ir = lp(r.normal(size=ir_n), 1100) * np.exp(-it * 1.9) * .030
        for d, g in ((.0, 1), (.31, .20), (.74, .26), (1.18, .15), (1.75, .09)): ir[int((d + c * .013) * sr)] += g
        out[:, c] = fftconvolve(dry[:, c], ir)[:n]
        # 江水、人群的嗡嗡声、风扫过话筒
        out[:, c] += bp(r.normal(size=n), 260, 1300) * (.011 + .007 * np.sin(t * 1.7 + c) * np.sin(t * .63)) * (1 if river else .35) + lp(r.normal(size=n), 160) * (0 if river else .05); out[:, c] += lp(r.normal(size=n), 90) * .10 * np.clip(np.interp(t, np.arange(0, 40, .5), r.random(80)) - .45, 0, 1)
        for v in range(16 if river else 0):
            env = np.clip(np.interp(t, np.arange(0, DUR + 1, .19), r.random(int((DUR + 1) / .19) + 1)[:len(np.arange(0, DUR + 1, .19))]) - .5, 0, 1); f0 = r.uniform(100, 250) * (1 + .1 * np.interp(t, np.arange(0, 20, .4), r.normal(size=50))); ph = 2 * np.pi * np.cumsum(f0) / sr
            out[:, c] += bp(sum(np.sin(ph * h) / h for h in range(1, 9)), r.uniform(350, 600), r.uniform(1100, 2200), 1) * env * .0075
    e = np.abs(out).max(1); g = np.ones(n); lv = 0.; blk = 480
    for i in range(0, n, blk): pk = e[i:i + blk].max(); lv = max(pk, lv * .985); g[i:i + blk] = min(1.5, .62 / max(lv, .25))      # 手机自动增益
    g = np.convolve(g, np.ones(960) / 960, 'same'); out = np.tanh(out * g[:, None] * 1.5) * .88; out *= np.clip(t / .15, 0, 1)[:, None] * np.clip((DUR - t) / .5, 0, 1)[:, None]
    with wave.open(path, 'wb') as f: f.setnchannels(2); f.setsampwidth(2); f.setframerate(sr); f.writeframes((out * 32767).clip(-32768, 32767).astype('<i2').tobytes())

