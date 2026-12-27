"""把素材合成一段"手机实拍"的烟花视频, 全程在线性光里计算。
用法: python film.py <素材目录> <输出.mp4> [缩放] [单帧秒数,逗号分隔 -> 只出静帧 png]
整段视频: 先 METER=1 (小缩放), 再并行若干个 RANGE=起,止, 最后不带变量运行一次。
依赖: numba "opencv-python-headless<5" imageio-ffmpeg scipy"""
import os; os.environ['OPENCV_IO_ENABLE_OPENEXR'] = '1'
import sys, math, subprocess
import numpy as np, cv2
from numba import njit, prange
from pyro import fbm, Shell, splat, bloom, tone, audio, smooth, D
SRC, DST = sys.argv[1:3]; K = float(sys.argv[3]) if len(sys.argv) > 3 else 1
STILLS = [float(x) for x in sys.argv[4].split(',')] if len(sys.argv) > 4 else None
FPS, DUR, SUB = 30, 18.0, 2
W, H = round(1300 * K), round(2240 * K); OW, OH = round(1080 * K) // 2 * 2, round(1920 * K) // 2 * 2
F = 1700 * K; PITCH, YAW = math.radians(17), math.radians(4); EYE = 5.6
rng = np.random.default_rng(21)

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
CL = fbm(1024, 3, 1.6); SM = [fbm(1024, 5 + i, 1.55) for i in range(3)]
# 城市夜空: 不是纯黑, 低处有灯光映着的灰橙色
glow_ = np.exp(-np.maximum(elev, 0) / .22)[..., None]
sky = np.array([.0065, .0075, .013]) + glow_ * np.array([.042, .030, .030]); m = cv2.remap(CL, ((azi * 520 + 300) % 1023).astype('f4'), ((900 / (elev + .35)) % 1023).astype('f4'), cv2.INTER_LINEAR)
sky = (sky * (1 + .22 * np.clip(m, -1, 2))[..., None]).astype(np.float32)

# 编排: 一发一发 -> 渐密 -> 金柳收尾
show = [Shell(2.2, -14, 118, 'mum', 'gold'), Shell(4.6, 26, 104, 'peony', 'red', 'white'), Shell(6.2, -30, 122, 'peony', 'blue', size=.9), Shell(6.7, 14, 138, 'crackle', 'gold', size=.95),
        Shell(8.5, 34, 124, 'peony', 'green', 'violet'), Shell(9.0, -24, 100, 'palm', 'gold'), Shell(10.3, 4, 132, 'ring', 'violet'), Shell(10.35, 4, 132, 'peony', 'pink', size=.62),
        Shell(11.7, -36, 112, 'mum', 'white', size=.9), Shell(11.95, 40, 114, 'peony', 'red'), Shell(12.25, 2, 98, 'crackle', 'green'),
        Shell(13.4, -20, 134, 'willow', 'gold', size=1.12), Shell(13.65, 30, 126, 'willow', 'gold', size=1.05)]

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
                h1 = hsh(x + j * 7919, y, seed) * .999998 + 1e-6; h2 = hsh(x, y + j * 6101, seed + 7) * 6.2832; q = math.sqrt(-2 * math.log(h1)) * sg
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
    audio(DST + '.wav', show, DUR); open(DST + '.txt', 'w').write(''.join(f"file '{os.path.abspath(p)}'\n" for p in sorted(glob.glob(DST + '.[0-9]*.mp4'))))
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', DST + '.txt', '-i', DST + '.wav', '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', DST], check=True)
