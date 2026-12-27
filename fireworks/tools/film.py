"""把素材合成一段"手机实拍"的烟花视频, 全程在线性光里计算。
用法: python film.py <素材目录> <输出.mp4> [缩放] [单帧秒数,逗号分隔 -> 只出静帧 png]
整段视频: 先 METER=1 (小缩放), 再并行若干个 RANGE=起,止, 最后不带变量运行一次。
依赖: numba opencv-python-headless imageio-ffmpeg scipy"""
import os; os.environ['OPENCV_IO_ENABLE_OPENEXR'] = '1'
import sys, math, subprocess, wave
import numpy as np, cv2
from numba import njit, prange
from scipy.signal import butter, sosfilt, fftconvolve
SRC, DST = sys.argv[1:3]; K = float(sys.argv[3]) if len(sys.argv) > 3 else 1
STILLS = [float(x) for x in sys.argv[4].split(',')] if len(sys.argv) > 4 else None
FPS, DUR, SUB = 30, 18.0, 2
W, H = round(1300 * K), round(2240 * K); OW, OH = round(1080 * K) // 2 * 2, round(1920 * K) // 2 * 2
F = 1700 * K; PITCH, YAW = math.radians(17), math.radians(4); EYE = 5.6
rng = np.random.default_rng(21); smooth = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((x - a) / (b - a), 0, 1))

def plate(n):
    p = f'{SRC}/{n}.exr'; im = cv2.imread(p, cv2.IMREAD_UNCHANGED).astype(np.float32)
    if im.shape[1] != W: im = cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA if im.shape[1] > W else cv2.INTER_CUBIC)
    im[..., :3] = im[..., 2::-1]; return np.maximum(im, 0)
city, near = plate('base'), plate('near'); clit = [plate(f'lit{i}')[..., :3] for i in (0, 1)]; nlit = [plate(f'nlit{i}')[..., :3] for i in (0, 1)]
scr = plate('screens')[..., :3].mean(2); scr = cv2.morphologyEx(scr, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (round(27 * K) | 1,) * 2)); scr = np.where(scr > .12, scr, 0); quads = np.load(SRC + '/screens.npy').astype(np.float32) * [W, H]

# 每个像素的视线方向
cp, sp, cy, sy = math.cos(PITCH), math.sin(PITCH), math.cos(YAW), math.sin(YAW)
fw = np.array([sy * cp, cy * cp, sp]); rt = np.array([cy, -sy, 0]); up = np.array([-sy * sp, -cy * sp, cp])   # x 右, y 前, z 上
X, Y = np.meshgrid((np.arange(W) + .5 - W / 2) / F, -(np.arange(H) + .5 - H / 2) / F)
ray = (fw + X[..., None] * rt + Y[..., None] * up).astype(np.float32); ray /= np.linalg.norm(ray, axis=2, keepdims=True)
elev = np.arcsin(ray[..., 2]); azi = np.arctan2(ray[..., 0], ray[..., 1])
def fbm(n, seed, beta=1.75):
    r = np.random.default_rng(seed); f = np.hypot(np.fft.fftfreq(n)[:, None], np.fft.rfftfreq(n)[None]); f[0, 0] = 1
    a = np.fft.irfft2(np.fft.rfft2(r.normal(size=(n, n))) / f ** beta, (n, n)); a -= a.mean(); return (a / a.std()).astype(np.float32)
CL = fbm(1024, 3, 1.6); SM = [fbm(1024, 5 + i, 1.55) for i in range(3)]
# 城市夜空: 不是纯黑, 低处有灯光映着的灰橙色
glow_ = np.exp(-np.maximum(elev, 0) / .22)[..., None]
sky = np.array([.0065, .0075, .013]) + glow_ * np.array([.042, .030, .030]); m = cv2.remap(CL, ((azi * 520 + 300) % 1023).astype('f4'), ((900 / (elev + .35)) % 1023).astype('f4'), cv2.INTER_LINEAR)
sky = (sky * (1 + .22 * np.clip(m, -1, 2))[..., None]).astype(np.float32)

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
# 编排: 一发一发 -> 渐密 -> 金柳收尾
show = [Shell(2.2, -14, 118, 'mum', 'gold'), Shell(4.6, 26, 104, 'peony', 'red', 'white'), Shell(6.2, -30, 122, 'peony', 'blue', size=.9), Shell(6.7, 14, 138, 'crackle', 'gold', size=.95),
        Shell(8.5, 34, 124, 'peony', 'green', 'violet'), Shell(9.0, -24, 100, 'palm', 'gold'), Shell(10.3, 4, 132, 'ring', 'violet'), Shell(10.35, 4, 132, 'peony', 'pink', size=.62),
        Shell(11.7, -36, 112, 'mum', 'white', size=.9), Shell(11.95, 40, 114, 'peony', 'red'), Shell(12.25, 2, 98, 'crackle', 'green'),
        Shell(13.4, -20, 134, 'willow', 'gold', size=1.12), Shell(13.65, 30, 126, 'willow', 'gold', size=1.05)]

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
def project(p):
    d = p - np.array([0, 0, 0.]); z = d @ fw; return W / 2 + d @ rt / z * F, H / 2 - d @ up / z * F

# ---------- 江面 ----------
@njit(fastmath=True, cache=True)
def hsh(i, j, s):
    n = (i * 374761393 + j * 668265263 + s * 1442695041) & 0xffffffff; n = ((n ^ (n >> 13)) * 1274126177) & 0xffffffff; return ((n ^ (n >> 16)) & 0xffff) / 65535.
@njit(fastmath=True, cache=True)
def vn(x, y, s):
    i = math.floor(x); j = math.floor(y); f = x - i; g = y - j; f = f * f * (3 - 2 * f); g = g * g * (3 - 2 * g); i = int(i); j = int(j)
    a = hsh(i, j, s); b = hsh(i + 1, j, s); c = hsh(i, j + 1, s); d = hsh(i + 1, j + 1, s); return (a + (b - a) * f + (c - a) * g + (a - b - c + d) * f * g) * 2 - 1
@njit(parallel=True, fastmath=True, cache=True)
def water(out, scene, y0, t, F_, cp, sp, cy, sy, seed, cover):
    H_, W_ = scene.shape[:2]; NT = 40
    for y in prange(y0, H_):
        for x in range(W_):
            if cover[y, x] > .995: continue
            a = (x + .5 - W_ / 2) / F_; b = -(y + .5 - H_ / 2) / F_
            dx = sy * cp + a * cy - b * sy * sp; dy = cy * cp - a * sy - b * cy * sp; dz = sp + b * cp; l = math.sqrt(dx * dx + dy * dy + dz * dz); dx /= l; dy /= l; dz /= l
            if dz > -.002: continue
            T = 5.6 / -dz; px = dx * T; py = dy * T; foot = T / F_ / max(-dz, .02) * .5; f = .10; amp = .040; sx = 0.; sz = 0.; lost = 1e-5
            for o in range(7):
                w = 1 - min(max((f * foot - .2) / .6, 0), 1)
                if w > 0:
                    u = px * f + t * .16 * (1 + o * .5); v = py * f * 1.35 - t * .3 * (1 + o * .5); sx += w * amp * vn(u + o * 17.3, v, o); sz += w * amp * vn(u, v + o * 31.7, o + 50)
                lost += (1 - w) * amp * amp * .33; f *= 2.05; amp *= .97
            sg = math.sqrt(lost) + .012; r = 0.; g = 0.; e = 0.
            for j in range(NT):
                h1 = hsh(x + j * 7919, y, seed) + 1e-6; h2 = hsh(x, y + j * 6101, seed + 7) * 6.2832; q = math.sqrt(-2 * math.log(h1)) * sg
                nx = -(sx + q * math.cos(h2)); ny = -(sz + q * math.sin(h2)); nl = 1 / math.sqrt(1 + nx * nx + ny * ny); nx *= nl; ny *= nl; nz = nl
                dn = dx * nx + dy * ny + dz * nz; rx = dx - 2 * dn * nx; ry = dy - 2 * dn * ny; rz = abs(dz - 2 * dn * nz); Fr = .02 + .98 * (1 - min(abs(dn), 1)) ** 5
                w_ = rx * sy * cp + ry * cy * cp + rz * sp
                if w_ <= .05: continue
                u = W_ / 2 + (rx * cy - ry * sy) / w_ * F_; v = H_ / 2 - (-rx * sy * sp - ry * cy * sp + rz * cp) / w_ * F_
                ui = int(abs(u)); vi = int(v)
                if ui >= W_: ui = 2 * W_ - 2 - ui
                if ui < 0 or ui >= W_: ui = x
                vi = min(max(vi, 0), H_ - 1); r += scene[vi, ui, 0] * Fr; g += scene[vi, ui, 1] * Fr; e += scene[vi, ui, 2] * Fr
            m_ = 1 - city_a(cover, y, x)
            out[y, x, 0] += (r / NT + .0012) * m_; out[y, x, 1] += (g / NT + .0018) * m_; out[y, x, 2] += (e / NT + .0026) * m_
@njit(cache=True)
def city_a(c, y, x): return c[y, x]
Y0 = int(np.argmax((elev < -.002).any(1)))

# ---------- 烟 ----------
def smoke(t):
    """每发留下一团烟, 顺风飘散, 被当时的光照亮"""
    d = np.zeros((H // 4, W // 4), np.float32); gy, gx = np.mgrid[0:H // 4, 0:W // 4].astype(np.float32)
    for i, s in enumerate(show):
        a = t - s.t
        if a < .15: continue
        p = s.o + [2.8 * a, 0, -1.0 * a]; x, y = project(p[None]); R = F * (30 * s.size * (1 - math.exp(-a * 1.6)) + 2.4 * a) / D / 4; x, y = x[0] / 4, y[0] / 4
        q = (gx - x) / R, (gy - y) / R; r2 = q[0] ** 2 + (q[1] * 1.15) ** 2; k = r2 < 7
        if not k.any(): continue
        n = SM[i % 3][((q[1][k] * 120 + 400 + i * 131 + a * 5).astype(int)) % 1024, ((q[0][k] * 120 + 500 + i * 77 - a * 3).astype(int)) % 1024]
        d[k] += (np.exp(-r2[k] * 1.1) * np.clip(.5 + .55 * n, 0, 2) * min(1, a / 1.0) * math.exp(-a / 11) * .62 * s.size).astype('f4')
    return cv2.resize(cv2.GaussianBlur(d, (0, 0), 1.2 * K + .3), (W, H), interpolation=cv2.INTER_CUBIC).clip(0)

def bloom(im):
    o = im * .80; b = im
    for w, n in ((.085, 1), (.05, 2), (.03, 3), (.02, 4), (.012, 5)):
        b = cv2.GaussianBlur(cv2.resize(b, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), (0, 0), 1.7); o = o + w * cv2.resize(b, (im.shape[1], im.shape[0]), interpolation=cv2.INTER_LINEAR)
    return o
def tone(x):
    """接近手机的曲线: 高光先变浅再过曝"""
    pk = x.max(2, keepdims=True); over = np.clip(np.log2(pk + 1e-6) / 4.5, 0, 1); x = x * (1 - over * .55) + pk * over * .55
    y = (x * (2.51 * x + .03)) / (x * (2.43 * x + .59) + .14); return np.clip(y, 0, 1) ** (1 / 2.2)

# 手抖: 低频漂移 + 细微颤动, 开场抬一下手
def wob(t, s, f): return sum(math.sin(t * f * k * 6.283 + s * k * 1.7) / k for k in (1, 2.3, 3.7)) / 1.6
def hand(t):
    f = 1080 * K; return (f * (.011 * wob(t, 1, .13) + .0016 * wob(t, 4, 1.3)), f * (.013 * wob(t, 2, .11) + .0018 * wob(t, 7, 1.1) + .040 * math.exp(-t * 1.1)), .008 * wob(t, 3, .10) + .0012 * wob(t, 5, .9))
last = None
def render(t, ev, fi):
    global last
    L = np.zeros((2, 3)); FL = np.zeros((H, W, 3), np.float32); dt = 1 / 48
    for s in show:
        l = s.light(t); w = np.clip((s.o[0] + 60) / 135, 0, 1); L[0] += l * (1 - w); L[1] += l * w; out = []; s.emit(t, dt, out)
        for p, q, c in out:
            x0, y0 = project(p); x1, y1 = project(q); splat(FL, x0, y0, x1, y1, np.asarray(c, float) * 1.0, max(.55, .95 * K))
    tot = L.sum(0); sm = smoke(t)[..., None]; blur = cv2.GaussianBlur(cv2.resize(FL, (W // 8, H // 8), interpolation=cv2.INTER_AREA), (0, 0), 26 * K + 1); blur = cv2.resize(blur, (W, H))
    a = 1 - np.exp(-sm * 1.1); sc = sky + tot * .0035; sc = sc * (1 - a) + a * (np.array([.020, .017, .018]) + blur * 1.5 + tot * .020); sc = sc + FL * (1 - a * .35)
    ct = city[..., :3] * .85 + (clit[0] * L[0] + clit[1] * L[1]) * .085; ca = city[..., 3:]; sc = (sc * (1 - ca) + ct + FL * ca).astype(np.float32)
    lo = elev < -.002; wm = lo[..., None] & (ca < .5); refl = sc.copy(); sc = np.where(wm, 0, sc).astype(np.float32)
    # 倒影只看得到水面以上的东西
    water(sc, refl, Y0, t, F, cp, sp, cy, sy, fi & 1023, COVER)
    nl = near[..., :3] * .8 + (nlit[0] * L[0] + nlit[1] * L[1]) * .10; k = near[..., 3:]; o = sc * (1 - k) + nl
    dx, dy, an = hand(t); c_, s_ = math.cos(an), math.sin(an); M = np.float32([[c_, -s_, W / 2 + dx - c_ * OW / 2 + s_ * OH / 2], [s_, c_, H / 2 + dy - s_ * OW / 2 - c_ * OH / 2]])
    # 别人手机屏幕里也在拍同一片天
    if last is not None:
        g = np.zeros((H, W, 3), np.float32); lh, lw = last.shape[:2]
        for i, q in enumerate(quads):
            z = .62 + .1 * i; cx = lw * (.5 + .06 * (i * 2 - 1)); src = np.float32([[cx - lw * z / 2, lh * .06], [cx + lw * z / 2, lh * .06], [cx + lw * z / 2, lh * (.06 + z)], [cx - lw * z / 2, lh * (.06 + z)]])
            P = cv2.getPerspectiveTransform(src, q.astype(np.float32)); g += cv2.warpPerspective(last, P, (W, H), flags=cv2.INTER_AREA)
        o = o + cv2.GaussianBlur(g, (0, 0), 1.6 * K) * scr[..., None] * 1.5
    o = cv2.warpAffine(o.astype(np.float32), M, (OW, OH), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    lum = o @ np.float32([.25, .65, .1]); meter = float(np.minimum(lum, 1.2).mean()); 
    o = bloom(o); im = tone(o * ev); last = np.clip(im, 0, 1).astype(np.float32) ** 2.2
    return im, meter
near_a = near[..., 3]; COVER = np.where(elev < -.002, np.maximum(near_a, city[..., 3]), 1).astype(np.float32)
nz = [rng.normal(0, 1, (OH + 64, OW + 64, 3)).astype(np.float32) for _ in range(3)]; nz = [cv2.GaussianBlur(n, (0, 0), .7) * 1.6 for n in nz]
vy, vx = np.mgrid[-1:1:OH * 1j, -1:1:OW * 1j]; VIG = (1 - .16 * (vx ** 2 + vy ** 2) ** 1.2)[..., None].astype(np.float32)
def finish(im, fi, ev):
    im = im * VIG; im = im + (im - cv2.GaussianBlur(im, (0, 0), 1.1)) * .35      # 手机锐化
    n = nz[fi % 3]; a, b = rng.integers(0, 64, 2); g = n[a:a + OH, b:b + OW]; g = g * [.6, .5, .8] + g.mean(2, keepdims=True) * .7
    im = im + g * (.0065 + .006 * np.sqrt(np.clip(1 - im, 0, 1))) * min(1.4, ev / 2.2); return (np.clip(im, 0, 1) * 255 + .5).astype(np.uint8)

# ---------- 声音 ----------
def audio(path):
    sr = 48000; n = int((DUR + .1) * sr); r = np.random.default_rng(9); t = np.arange(n) / sr; out = np.zeros((n, 2)); dry = np.zeros((n, 2))
    bp = lambda x, a, b, k=2: sosfilt(butter(k, [a, b], 'band', fs=sr, output='sos'), x); lp = lambda x, a, k=2: sosfilt(butter(k, a, fs=sr, output='sos'), x); hp = lambda x, a: sosfilt(butter(2, a, 'high', fs=sr, output='sos'), x)
    def put(x, at, pan, g):
        i = int(at * sr)
        if i >= n or i < 0: return
        x = x[:n - i] * g; dry[i:i + len(x), 0] += x * math.sqrt(.5 - pan * .35); dry[i:i + len(x), 1] += x * math.sqrt(.5 + pan * .35)
    for s in show:
        dist = np.linalg.norm(s.o) / 343; pan = s.o[0] / 60; m = int(2.6 * sr); tt = np.arange(m) / sr; w = r.normal(size=m)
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
        out[:, c] += bp(r.normal(size=n), 260, 1300) * (.011 + .007 * np.sin(t * 1.7 + c) * np.sin(t * .63)); out[:, c] += lp(r.normal(size=n), 90) * .10 * np.clip(np.interp(t, np.arange(0, 20, .5), r.random(40)) - .45, 0, 1)
        for v in range(16):
            env = np.clip(np.interp(t, np.arange(0, DUR + 1, .19), r.random(int((DUR + 1) / .19) + 1)[:len(np.arange(0, DUR + 1, .19))]) - .5, 0, 1); f0 = r.uniform(100, 250) * (1 + .1 * np.interp(t, np.arange(0, 20, .4), r.normal(size=50))); ph = 2 * np.pi * np.cumsum(f0) / sr
            out[:, c] += bp(sum(np.sin(ph * h) / h for h in range(1, 9)), r.uniform(350, 600), r.uniform(1100, 2200), 1) * env * .0075
    e = np.abs(out).max(1); g = np.ones(n); lv = 0.; blk = 480
    for i in range(0, n, blk): pk = e[i:i + blk].max(); lv = max(pk, lv * .985); g[i:i + blk] = min(1.5, .62 / max(lv, .25))      # 手机自动增益
    g = np.convolve(g, np.ones(960) / 960, 'same'); out = np.tanh(out * g[:, None] * 1.5) * .88; out *= np.clip(t / .15, 0, 1)[:, None] * np.clip((DUR - t) / .5, 0, 1)[:, None]
    with wave.open(path, 'wb') as f: f.setnchannels(2); f.setsampwidth(2); f.setframerate(sr); f.writeframes((out * 32767).clip(-32768, 32767).astype('<i2').tobytes())

EV0 = 2.6
if STILLS:
    for t in STILLS:
        render(t - .05, EV0 * .7, 0); _, m_ = render(t, EV0, 0); ev = EV0 / (1 + m_ * 5); im, _ = render(t, ev, 1); print(t, round(m_, 4), round(ev, 2), flush=True); cv2.imwrite(DST.replace('.mp4', f'_{t:g}.png'), finish(im, 1, ev)[..., ::-1])
elif os.environ.get('METER'):   # 先用小尺寸跑一遍, 记下自动曝光曲线, 这样正片可以分段并行
    ev, L_ = EV0, []
    for fi in range(int(DUR * FPS)):
        L_.append(ev); _, m_ = render(fi / FPS, ev, fi); want = EV0 / (1 + m_ * 5); ev += (want - ev) * (.22 if want < ev else .045)   # 压得快, 恢复得慢
    np.save(DST + '.ev.npy', L_)
elif os.environ.get('RANGE'):
    import imageio_ffmpeg
    a, b = map(int, os.environ['RANGE'].split(',')); evs = np.load(DST + '.ev.npy')
    ff = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{OW}x{OH}', '-r', str(FPS), '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12', '-pix_fmt', 'yuv420p', f'{DST}.{a:04d}.mp4'], stdin=subprocess.PIPE)
    if a: render((a - 1) / FPS, evs[a - 1], a - 1)
    for fi in range(a, b): ff.stdin.write(finish(render(fi / FPS, evs[fi], fi)[0], fi, evs[fi]).tobytes()); fi % 15 or print(fi, flush=True)
    ff.stdin.close(); ff.wait()
else:   # METER=1 -> 若干个 RANGE=起,止 -> 最后不带变量运行一次, 拼接并配上声音
    import imageio_ffmpeg, glob
    audio(DST + '.wav'); open(DST + '.txt', 'w').write(''.join(f"file '{os.path.abspath(p)}'\n" for p in sorted(glob.glob(DST + '.[0-9]*.mp4'))))
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', DST + '.txt', '-i', DST + '.wav', '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', DST], check=True)
