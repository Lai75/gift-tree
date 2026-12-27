"""在一张真实夜景照片上放烟花。现在的遮罩是按吉隆坡双子塔那张 960x540 的照片描的, 换照片要重描 SHAPES。
用法: python film_photo.py <照片, 宽 960 的整数倍> <输出.mp4> [缩放] [秒数,逗号 -> 只出静帧]
天台版: 设 ROOF=<film_roof.py 的输出目录>, 照片下半部换成泳池水面和天台前景
整段: METER=1 (小缩放) -> 并行若干个 RANGE=起,止 -> 不带变量运行一次"""
import os; os.environ['OPENCV_IO_ENABLE_OPENEXR'] = '1'
import sys, math, subprocess, glob
import numpy as np, cv2
from numba import njit, prange
from pyro import fbm, Shell, splat, bloom, tone, audio, smooth
SRC, DST = sys.argv[1:3]; K = float(sys.argv[3]) if len(sys.argv) > 3 else 1; STILLS = [float(x) for x in sys.argv[4].split(',')] if len(sys.argv) > 4 else None
FPS, DUR, TOP = 30, 21.0, 116                       # TOP: 往上补的天空 (原图像素)
Z = 2.2 * K; W, H = round(960 * Z), round((540 + TOP) * Z); OW, OH = round(1920 * K) // 2 * 2, round(1080 * K) // 2 * 2
M = .78 * Z; GX, GY = 469 * Z, (438 + TOP) * Z      # 双子塔 452 米高 -> 每米多少像素; 塔底位置
rng = np.random.default_rng(4)

# ---------- 照片: 天空/楼 分层 ----------
raw = cv2.imread(SRC)[..., ::-1].astype(np.float32) / 255; q = raw.shape[1] / 960
small = cv2.resize(raw, (960, 540), interpolation=cv2.INTER_AREA); g = small.max(2)
hi = np.zeros((540 * 4, 960 * 4), np.uint8)
def tower(cx): return [(cx - .6, 85), (cx + .6, 85), (cx + .9, 111), (cx + 2.6, 114), (cx + 2.8, 119), (cx + 6, 124), (cx + 9.5, 135), (cx + 13.5, 150), (cx + 16.3, 166), (cx + 16.8, 180), (cx + 19.8, 182), (cx + 20.4, 213), (cx + 23.2, 216), (cx + 23.5, 300), (cx - 23.5, 300), (cx - 23.2, 216), (cx - 20.4, 213), (cx - 19.8, 182), (cx - 16.8, 180), (cx - 16.3, 166), (cx - 13.5, 150), (cx - 9.5, 135), (cx - 6, 124), (cx - 2.8, 119), (cx - 2.6, 114), (cx - .9, 111)]
SHAPES = [tower(422.8), tower(515.4), [(648, 171), (687.6, 168.5), (687.6, 165), (689.6, 165), (689.6, 168.5), (717, 170), (717, 300), (648, 300)],
          [(39.3, 162), (40.3, 162), (41.5, 182), (43, 187), (47, 192), (47, 200), (44.3, 211), (44, 300), (35.5, 300), (35.2, 211), (32.5, 200), (32.5, 192), (36.5, 187), (38, 182)], [(828.6, 200), (829.6, 200), (830, 219), (828, 219)], [(834, 200), (835, 200), (835.4, 219), (833.6, 219)]]
for p in SHAPES: cv2.fillPoly(hi, [np.round(np.array(p) * 4 * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
bg = cv2.medianBlur((g * 255).astype(np.uint8), 31).astype(np.float32) / 255; ref = np.median(g[150:205], 0); ref = cv2.GaussianBlur(np.minimum(ref, .32)[None], (0, 0), 40)[0]
line = np.array([next((y for y in range(205, 262) if g[y, x] > ref[x] + .10), 232) for x in range(960)], float)
line = np.minimum(cv2.erode(line.astype(np.float32)[None], np.ones((1, 3)))[0], np.median(line) + 6)
yy = np.arange(540 * 4)[:, None] / 4; hi = np.maximum(hi, (np.clip((yy - np.repeat(line, 4)[None]) * 2 + .5, 0, 1) * 255).astype(np.uint8))
def fit(a):  return cv2.resize(a, (W, round(540 * Z)), interpolation=cv2.INTER_AREA if a.shape[1] > W else cv2.INTER_CUBIC)
inner = cv2.erode(hi, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))); sky_g = cv2.resize(cv2.erode(cv2.GaussianBlur(g, (0, 0), 1), np.ones((9, 9))), (960 * 4, 540 * 4)); fine = cv2.resize(raw, (960 * 4, 540 * 4)).max(2)
hi = np.maximum(inner, (hi * smooth(.05, .20, fine - sky_g)).astype(np.uint8))              # 边缘两像素按亮度抠, 免得塔边留一圈暗天空
off = H - round(540 * Z); mask = np.zeros((H, W), np.float32); mask[off:] = cv2.GaussianBlur(fit(hi), (0, 0), .8 * K).astype(np.float32) / 255
photo = np.zeros((H, W, 3), np.float32); photo[off:] = fit(raw).clip(0, 1)
ROOF = os.environ.get('ROOF'); n = round(72 * Z); photo[:off + n] = cv2.resize(photo[off:off + n], (W, off + n), interpolation=cv2.INTER_CUBIC)       # 72 行以上是纯天空, 拉长补到顶
soft = photo * (1 - mask[..., None]); soft = cv2.GaussianBlur(soft, (0, 0), 5 * K) / (cv2.GaussianBlur(1 - mask, (0, 0), 5 * K)[..., None] + 1e-3)
near_sky = cv2.GaussianBlur(mask, (0, 0), 5 * K)[..., None]; clean = np.where(near_sky > .02, photo, soft); photo = photo * mask[..., None] + clean * (1 - mask[..., None])
# 反解色调曲线, 让照片回到线性光, 这样能和烟花一起曝光
EV0 = 2.0; xs = np.concatenate([[0], np.geomspace(1e-5, 6, 4000)]); ys = tone(np.repeat(xs[:, None, None], 3, 2), 2.)[:, 0, 0]
lin = (np.interp(np.minimum(photo, .985), ys, xs) / EV0).astype(np.float32)
lum = lin @ np.float32([.25, .65, .1]); alb = (np.clip(cv2.GaussianBlur(lin, (0, 0), 1.2 * K) / (cv2.GaussianBlur(lum, (0, 0), 14 * K)[..., None] + .02), 0, 2.2) * .5 + .28) * mask[..., None]   # 楼面能反多少光
gy, gx = np.mgrid[0:H, 0:W].astype(np.float32)
face = .55 + .45 * np.clip(1 - (gy - GY + 260 * M) / (420 * M), 0, 1)                      # 越高的楼面受光越多
tw_p = cv2.GaussianBlur(rng.uniform(0, 60, (H, W)).astype(np.float32), (0, 0), 1.5 * K); tw_p = (tw_p - tw_p.mean()) * 9; far = (np.clip((off + 330 * Z - gy) / (90 * Z), 0, 1) * mask * smooth(.12, .5, lum)).astype(np.float32)
# ---------- 天台与泳池 ----------
HY, PF, EDGE_Y = (228 + TOP) * Z, 625 * Z, round((350.2 + TOP) * Z)
if ROOF:
    def plate(n_):
        im = cv2.imread(f'{ROOF}/{n_}.exr', cv2.IMREAD_UNCHANGED).astype(np.float32); im[..., :3] = im[..., 2::-1]; return np.maximum(cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA if im.shape[1] > W else cv2.INTER_LINEAR), 0)
    roof = plate('roof'); rl = [plate(f'rlit{i}')[..., :3] for i in (0, 1)]
@njit(fastmath=True, cache=True)
def hsh(i, j, s): n_ = (i * 374761393 + j * 668265263 + s * 1442695041) & 0xffffffff; n_ = ((n_ ^ (n_ >> 13)) * 1274126177) & 0xffffffff; return ((n_ ^ (n_ >> 16)) & 0xffff) / 65535.
@njit(fastmath=True, cache=True)
def vn(x, y, s):
    i = math.floor(x); j = math.floor(y); f = x - i; e = y - j; f = f * f * (3 - 2 * f); e = e * e * (3 - 2 * e); i = int(i); j = int(j)
    a = hsh(i, j, s); b = hsh(i + 1, j, s); c = hsh(i, j + 1, s); d = hsh(i + 1, j + 1, s); return (a + (b - a) * f + (c - a) * e + (a - b - c + d) * f * e) * 2 - 1
@njit(parallel=True, fastmath=True, cache=True)
def pool(img, scene, cover, y0, hy, pf, t, seed, glow):
    H_, W_ = img.shape[:2]; NT = 26
    for y in prange(y0, H_):
        for x in range(W_):
            if cover[y, x] > .995: continue
            dx = (x + .5 - W_ / 2) / pf; dz = (hy - y - .5) / pf; l = math.sqrt(dx * dx + 1 + dz * dz); T = 1.74 / -dz; px = dx * T; py = T; sx = 0.; sy = 0.; f = .55; amp = .016
            for o in range(5):
                u = px * f + t * (.22 + .13 * o); v = py * f * 1.25 - t * (.30 + .17 * o); sx += amp * vn(u + o * 17.3, v, o); sy += amp * vn(u, v + o * 31.7, o + 50); f *= 2.1; amp *= .74
            r = 0.; g = 0.; b = 0.; Fr = 0.
            for j in range(NT):
                h1 = hsh(x + j * 7919, y, seed) * .999998 + 1e-6; h2 = hsh(x, y + j * 6101, seed + 7) * 6.2832; q = math.sqrt(-2 * math.log(h1)) * .0045; nx = -(sx + q * math.cos(h2)); ny = -(sy + q * math.sin(h2)); nl = 1 / math.sqrt(1 + nx * nx + ny * ny)
                a = dx / l; c = 1 / l; e = dz / l; nx *= nl; ny *= nl; dn = a * nx + c * ny + e * nl; rx = a - 2 * dn * nx; ry = max(c - 2 * dn * ny, .05); rz = abs(e - 2 * dn * nl); k = .02 + .98 * (1 - min(abs(dn), 1)) ** 5; Fr += k
                ui = int(W_ / 2 + rx / ry * pf); vi = int(hy - rz / ry * pf); ui = min(max(ui, 0), W_ - 1); vi = min(max(vi, 0), H_ - 1); r += scene[vi, ui, 0] * k; g += scene[vi, ui, 1] * k; b += scene[vi, ui, 2] * k
            # 池底灯光: 青绿色, 透过水波微微晃动
            ca = (1 - abs(vn(px * 2.1 + sx * 45 + t * .25, py * 2.1 + sy * 45, 90))) ** 2 * (1 - abs(vn(px * 3.3 - sy * 40 - t * .2, py * 3.3 + sx * 40 + t * .15, 91))) ** 2; ca = ca * .75 + .62; d = (1 - Fr / NT) * glow * ca * (.55 + .45 * math.exp(-(py - 3) * .16))
            img[y, x, 0] = r / NT * 1.4 + d * .05; img[y, x, 1] = g / NT * 1.4 + d * .62; img[y, x, 2] = b / NT * 1.4 + d * .70
SM = [fbm(1024, 5 + i, 1.55) for i in range(3)]

# ---------- 编排 (x: 离双子塔的米数, z: 高度) ----------
def S(t, x, z, k, c, c2=None, size=1.): return Shell(t, x, z - 45, k, c, c2, size * 2.05, y=0.)
show = [S(2.0, 0, 512, 'mum', 'gold', None, 1.1), S(3.9, -210, 455, 'peony', 'red', 'white'), S(4.5, 215, 470, 'peony', 'blue', None, 1.), S(6.1, -90, 535, 'crackle', 'gold'), S(6.7, 120, 440, 'peony', 'green', 'violet', .9), S(7.1, -330, 420, 'mum', 'white', None, .85),
        S(8.6, 330, 440, 'palm', 'gold', None, 1.), S(9.0, -200, 500, 'ring', 'violet'), S(9.04, -200, 500, 'peony', 'pink', None, .62), S(10.2, 60, 540, 'mum', 'red', None, 1.05), S(11.0, -380, 450, 'peony', 'blue', 'white', .9), S(11.4, 250, 500, 'crackle', 'green'),
        S(12.6, -120, 440, 'palm', 'gold'), S(12.9, 150, 440, 'palm', 'gold'), S(13.9, -300, 510, 'peony', 'green'), S(14.1, 0, 470, 'peony', 'red', 'gold', 1.1), S(14.3, 300, 510, 'peony', 'violet'),
        S(15.7, -250, 500, 'willow', 'gold', None, 1.1), S(16.0, 0, 545, 'willow', 'gold', None, 1.3), S(16.3, 250, 500, 'willow', 'gold', None, 1.1)]
for s in show: s.ground[2] = 60; s.wind = np.array([3.4, 0, 0])
def project(p): return GX + p[:, 0] * M, GY - p[:, 2] * M

def smoke(t):
    h, w = H // 4, W // 4; d = np.zeros((h, w), np.float32); y_, x_ = np.mgrid[0:h, 0:w].astype(np.float32)
    for i, s in enumerate(show):
        a = t - s.t
        if a < .15: continue
        x, y = project((s.o + [4.2 * a, 0, -1.2 * a])[None]); R = M * (34 * s.size * (1 - math.exp(-a * 1.5)) + 3.2 * a) / 4; u = (x_ - x[0] / 4) / R; v = (y_ - y[0] / 4) / R; u = u + .35 * np.sin(v * 2.1 + i); r2 = (u * .8) ** 2 + (v * 1.25) ** 2; k = r2 < 7
        if not k.any(): continue
        n = SM[i % 3][((v[k] * 120 + 400 + i * 131 + a * 5).astype(int)) % 1024, ((u[k] * 120 + 500 + i * 77 - a * 3).astype(int)) % 1024]; d[k] += (np.exp(-r2[k] * 1.1) * np.clip(.25 + .75 * n, 0, 2.2) * min(1, a) * math.exp(-a / 11) * .30 * s.size).astype('f4')
    return cv2.resize(cv2.GaussianBlur(d, (0, 0), 1.2 * K + .3), (W, H), interpolation=cv2.INTER_CUBIC).clip(0)

def wob(t, s, f): return sum(math.sin(t * f * k * 6.283 + s * k * 1.7) / k for k in (1, 2.3, 3.7)) / 1.6
def camera(t):
    """从高楼上望出去: 先看城市, 烟花升起后慢慢抬头"""
    u = float(smooth(.6, 6.5, t)); wd = (900 - 26 * u + 40 * float(smooth(14.5, 18.5, t))) * Z; ht = wd * 9 / 16; cx = 474 * Z + (1.6 * wob(t, 1, .09) + .12 * wob(t, 4, 1.1)) * Z; b = 536 - 116 * u + (1.4 * wob(t, 2, .08) + .12 * wob(t, 7, 1.0))
    if ROOF: wd = (936 - 22 * float(smooth(0, 9, t)) + 26 * float(smooth(14.5, 19, t))) * Z; ht = wd * 9 / 16; b = 498 - 26 * u + (1.0 * wob(t, 2, .08) + .10 * wob(t, 7, 1.0)); cx = 480 * Z + (1.4 * wob(t, 1, .09) + .10 * wob(t, 4, 1.1)) * Z
    y1 = min((b + TOP) * Z, H - 1); y0 = max(y1 - ht, 0); cx = np.clip(cx, wd / 2, W - wd / 2); an = .0016 * wob(t, 3, .08); f = wd / OW; c, s = f * math.cos(an), f * math.sin(an)
    return np.float32([[c, -s, cx - c * OW / 2 + s * OH / 2], [s, c, y0 + ht / 2 - s * OW / 2 - c * OH / 2]])
def render(t, ev, fi=0):
    FL = np.zeros((H, W, 3), np.float32); spill = np.zeros((H // 8, W // 8, 3), np.float32); tot = np.zeros(3); sy, sx = np.mgrid[0:H // 8, 0:W // 8].astype(np.float32) * 8
    for s in show:
        l = s.light(t); out = []; s.emit(t, 1 / 32, out)
        if l.any(): x, y = project(s.o[None]); r2 = ((sx - x[0]) ** 2 + (sy - y[0]) ** 2) / (260 * M) ** 2; spill += (l[None, None] * (1 / (1 + r2) ** 1.4)[..., None]).astype('f4'); tot += l
        for p, q_, c in out: x0, y0 = project(p); x1, y1 = project(q_); splat(FL, x0, y0, x1, y1, np.asarray(c, float) * .95, max(.5, .72 * K))
    spill = cv2.resize(spill, (W, H)); a = 1 - np.exp(-smoke(t)[..., None] * 1.1); blur = cv2.resize(cv2.GaussianBlur(cv2.resize(FL, (W // 8, H // 8), interpolation=cv2.INTER_AREA), (0, 0), 30 * K + 1), (W, H))
    sky = lin + spill * .0035; sky = sky * (1 - a) + a * (np.float32([.020, .024, .034]) + blur * 1.3 + spill * .020) + FL * (1 - a * .35)
    tw = 1 + .30 * far * np.sin(t * 6.5 + tw_p); cty = lin * tw[..., None] + alb * spill * (.062 * face)[..., None] + blur * .10
    o = sky * (1 - mask[..., None]) + cty * mask[..., None]
    if ROOF:
        o = np.ascontiguousarray(o, np.float32); o[EDGE_Y - max(1, round(1.2 * K)):EDGE_Y + 1] *= .35; pool(o, o.copy(), roof[..., 3], EDGE_Y + 1, HY, PF, t, fi & 1023, .055)
        L = np.zeros((2, 3))
        for s in show: w_ = np.clip((s.o[0] + 230) / 460, 0, 1); q_ = s.light(t); L[0] += q_ * (1 - w_); L[1] += q_ * w_
        o = o * (1 - roof[..., 3:]) + roof[..., :3] * .75 + (rl[0] * L[0] + rl[1] * L[1]) * .040
    o = cv2.warpAffine(o.astype(np.float32), camera(t), (OW, OH), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    m_ = float(np.minimum(o @ np.float32([.25, .65, .1]), 1.).mean()); b = o + (bloom(o) - o * .80) * .75 * float(min(1, .35 + tot.sum() / 6)); return tone(b * ev, 2.), m_
vy, vx = np.mgrid[-1:1:OH * 1j, -1:1:OW * 1j]; VIG = (1 - .10 * (vx ** 2 + vy ** 2) ** 1.2)[..., None].astype(np.float32); nz = [cv2.GaussianBlur(rng.normal(0, 1, (OH + 64, OW + 64, 3)).astype(np.float32), (0, 0), .7) * 1.6 for _ in range(3)]
def finish(im, fi):
    im = im * VIG; a, b = rng.integers(0, 64, 2); g_ = nz[fi % 3][a:a + OH, b:b + OW]; im = im + (im - cv2.GaussianBlur(im, (0, 0), 1.1)) * .2 + (g_ * [.6, .5, .8] + g_.mean(2, keepdims=True) * .7) * .0085
    return (np.clip(im, 0, 1) * 255 + .5).astype(np.uint8)
base = render(0, EV0)[1]; aim = lambda m_: EV0 / (1 + max(0, m_ - base) * 6)
if STILLS:
    for t in STILLS: ev = aim(render(t, EV0)[1]); print(t, round(ev, 2), flush=True); cv2.imwrite(DST.replace('.mp4', f'_{t:g}.png'), finish(render(t, ev)[0], 1)[..., ::-1])
elif os.environ.get('METER'):
    ev, L = EV0, []
    for fi in range(int(DUR * FPS)): L.append(ev); w_ = aim(render(fi / FPS, ev)[1]); ev += (w_ - ev) * (.22 if w_ < ev else .045)
    np.save(DST + '.ev.npy', L)
else:
    import imageio_ffmpeg; FF = [imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error']
    if os.environ.get('RANGE'):
        a, b = map(int, os.environ['RANGE'].split(',')); evs = np.load(DST + '.ev.npy')
        ff = subprocess.Popen(FF + ['-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{OW}x{OH}', '-r', str(FPS), '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12', '-pix_fmt', 'yuv420p', f'{DST}.{a:04d}.mp4'], stdin=subprocess.PIPE)
        for fi in range(a, b): ff.stdin.write(finish(render(fi / FPS, evs[fi], fi)[0], fi).tobytes()); fi % 15 or print(fi, flush=True)
        ff.stdin.close(); ff.wait()
    else:
        audio(DST + '.wav', show, DUR, lambda s: 1.0 + abs(s.o[0]) / 1500, 400, bool(ROOF)); open(DST + '.txt', 'w').write(''.join(f"file '{os.path.abspath(p)}'\n" for p in sorted(glob.glob(DST + '.[0-9]*.mp4'))))
        subprocess.run(FF + ['-f', 'concat', '-safe', '0', '-i', DST + '.txt', '-i', DST + '.wav', '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', DST], check=True)
