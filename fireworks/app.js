'use strict';
{
const $ = id => document.getElementById(id);
const rand = (a, b) => a + Math.random() * (b - a);
const pick = a => a[Math.random() * a.length | 0];
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;

// 真实烟花的发色来自不同的金属盐
const SALTS = [
  { name: '混色', css: 'conic-gradient(#ff5b5b,#ffc861,#6fe39a,#5fa8ff,#c58bff,#ff5b5b)' },
  { name: '锶红', rgb: [1, .27, .28] },
  { name: '钠金', rgb: [1, .68, .25] },
  { name: '钡绿', rgb: [.35, .95, .52] },
  { name: '铜蓝', rgb: [.32, .58, 1] },
  { name: '镁银', rgb: [.92, .94, 1] },
];
const VIOLET = [.76, .47, 1];
const COLORS = [...SALTS.slice(1).map(s => s.rgb), VIOLET];
let salt = 0;
const colour = () => SALTS[salt].rgb || pick(COLORS);

/* ---------- WebGL ---------- */
const canvas = $('gl'), ink = $('ink'), pen = ink.getContext('2d');
const gl = canvas.getContext('webgl2', { antialias: false, alpha: false });
const toast = (msg, ms = 2200) => {
  $('toast').textContent = msg; $('toast').hidden = false;
  clearTimeout(toast.t); if (ms) toast.t = setTimeout(() => $('toast').hidden = true, ms);
};
if (!gl) { toast('这个浏览器不支持 WebGL 2，换个新版浏览器再试', 0); throw new Error('WebGL2 unavailable'); }

function program(vs, fs) {
  const p = gl.createProgram();
  for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
    const s = gl.createShader(type);
    gl.shaderSource(s, '#version 300 es\nprecision highp float;\n' + src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    gl.attachShader(p, s);
  }
  gl.bindAttribLocation(p, 0, 'aVel'); gl.bindAttribLocation(p, 1, 'aCol'); gl.bindAttribLocation(p, 2, 'aMisc');
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
  const u = {};
  for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
    const n = gl.getActiveUniform(p, i).name; u[n.replace('[0]', '')] = gl.getUniformLocation(p, n);
  }
  return { p, u };
}

// 粒子位置全由公式算出：阻力 + 重力。尾迹就是同一颗粒子稍早的位置。
const sparks = program(`
in vec2 aVel; in vec3 aCol; in vec3 aMisc; // misc: 大小, 寿命, 随机数
uniform vec2 uRes, uOrigin; uniform float uAge, uDrag, uGrav, uHold, uDt, uTrail, uDpr, uWater, uMirror, uTime, uSpark;
out vec4 vCol;
void main(){
  float i = float(gl_InstanceID), t = uAge - i*uDt;
  gl_Position = vec4(2.,2.,0.,1.); gl_PointSize = 1.; vCol = vec4(0.);
  if(t < 0. || t > aMisc.y) return;
  float reach = (1.-exp(-uDrag*t))/uDrag, f = max(t-uHold*(.92+.16*aMisc.z), 0.);
  vec2 p = uOrigin + aVel*reach;
  p.y -= uGrav*(f-(1.-exp(-uDrag*f))/uDrag)/uDrag;
  p += .8*vec2(sin(uTime*3.+aMisc.z*40.), cos(uTime*2.6+aMisc.z*70.))*smoothstep(.5,1.5,t);
  float k = t/aMisc.y, fade = 1.-smoothstep(.5,1.,k);
  float tw = mix(1., .35+.65*step(.45,fract(aMisc.z*17.+uTime*(5.+aMisc.z*6.))), uSpark*smoothstep(.45,.7,k));
  float tail = 1.-i/uTrail;
  float a = fade*tw*tail*tail;
  if(uMirror > .5){
    float d = (p.y-uWater)*.42;
    if(d < 0.) return;
    p.y = uWater-d;
    p.x += sin(p.y*.23+uTime*2.1+aMisc.z*3.)*(2.+d*.06)+sin(p.y*.07-uTime)*3.;
    p.y += (aMisc.z-.5)*(3.+d*.16);
    a *= .17*(.55+.45*sin(p.y*1.3+uTime*4.+p.x*.05));
  }
  gl_Position = vec4(p/uRes*2.-1., 0., 1.);
  gl_PointSize = aMisc.x*uDpr*(.55+.45*tail);
  vCol = vec4(mix(aCol, vec3(1.), .8*exp(-t*4.5)+.12*(1.-min(i,1.))), a);
}`, `
in vec4 vCol; out vec4 o;
void main(){ vec2 q = gl_PointCoord*2.-1.; float r = dot(q,q);
  if(r > 1.) discard;
  float g = exp(-r*13.)+.2*exp(-r*3.2)*(1.-r);
  o = vec4(vCol.rgb*g*vCol.a, 0.); }`);

const scene = program(`
void main(){ vec2 p = vec2((gl_VertexID<<1)&2, gl_VertexID&2); gl_Position = vec4(p*2.-1.,0.,1.); }`, `
uniform vec2 uRes, uStrip; uniform float uDpr, uWater, uTime, uPart; uniform sampler2D uCity, uLit;
uniform vec3 uFlashPos[6], uFlashCol[6];
out vec4 o;
float h(vec2 p){ vec3 q = fract(vec3(p.xyx)*.1031); q += dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }
float n(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.-2.*f);
  return mix(mix(h(i),h(i+vec2(1,0)),f.x), mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x), f.y); }
float fbm(vec2 p){ float a = .5, s = 0.; for(int i=0;i<5;i++){ s += a*n(p); p = p*2.03+17.; a *= .5; } return s; }
vec3 flashAt(vec2 p, float grow){ vec3 c = vec3(0.);
  for(int i=0;i<6;i++){ vec2 d = (p-uFlashPos[i].xy)/(uFlashPos[i].z*grow); c += uFlashCol[i]*exp(-dot(d,d)); } return c; }
vec3 sky(vec2 p){
  float y = max(p.y-uWater,0.)/(uRes.y-uWater);
  vec3 c = mix(vec3(.47,.36,.42), vec3(.27,.25,.40), smoothstep(0.,.32,y));
  c = mix(c, vec3(.075,.10,.215), smoothstep(.12,.85,y));
  vec2 q = vec2((p.x-uRes.x*.5)/uRes.y, y);
  float cl = smoothstep(.46,.8, fbm(vec2(q.x*1.7+uTime*.004, y*6.5)+3.));
  c = mix(c, c*.72+vec3(.085,.055,.075)*(1.-y), cl*.75);
  vec2 g = floor(p/1.5); float s = h(g);
  c += step(.9993,s)*smoothstep(.35,.9,y)*(1.-cl)*(.12+.3*h(g+7.));
  // 烟雾被火光映亮
  c += flashAt(p,1.)*(.45+.9*fbm(p/uRes.y*7.+uTime*.02));
  return c;
}
vec4 city(vec2 p){
  vec2 uv = vec2((p.x-uRes.x*.5)/uStrip.x+.5, 1.-(p.y-uWater)/uStrip.y);
  if(uv.y < 0.) return vec4(0.);
  vec4 b = texture(uCity, uv); vec3 l = texture(uLit, uv).rgb;
  for(int i=0;i<6;i++){  // 三盏预渲染的灯按烟花的左右位置混合
    float x = clamp((uFlashPos[i].x-uRes.x*.5)/uStrip.x*2.7, -1., 1.);
    b.rgb += uFlashCol[i]*3.4*dot(l, vec3(max(-x,0.), 1.-abs(x), max(x,0.)))*b.a;
  }
  return b;
}
void main(){
  vec2 p = gl_FragCoord.xy/uDpr;
  float dither = (h(gl_FragCoord.xy)-.5)/255.;
  if(uPart < .5){ o = vec4(sky(p)+dither,1.); return; }
  if(p.y >= uWater){ o = city(p); return; }
  // 江面: 按透视摆放波浪，再把倒影沿竖直方向拉开
  float d = uWater-p.y, z = 1./(d/uWater+.045);
  vec2 w = vec2((p.x-uRes.x*.5)/uWater*z*2.2, z*5.);
  float a = n(w*vec2(1.6,2.2)+vec2(uTime*.5,uTime*1.1)), b2 = n(w*vec2(3.7,5.)-vec2(uTime*.7,-uTime*1.7)), e = n(w*vec2(.5,.8)+uTime*.35);
  float slope = (a-.5)*.9+(b2-.5)*.6+(e-.5)*.8;
  float amp = 5.+d*.62;
  vec3 c = vec3(0.);
  for(int i=0;i<7;i++){
    float k = (float(i)-3.)/3.;
    vec2 q = vec2(p.x+(b2-.5)*(1.5+d*.05)+k*.6, uWater+abs(d*1.05+slope*amp+k*(2.+d*.2))+.5);
    vec3 r = sky(vec2(q.x, uWater+(q.y-uWater)*1.6)); vec4 t = city(q);
    c += r*(1.-t.a)+t.rgb;
  }
  c /= 7.;
  float fres = clamp(.86-.42*d/uWater+slope*.28, .2, 1.);
  c = mix(vec3(.022,.032,.055), c, fres);
  o = vec4(c+dither,1.);
}`);

let W, H, dpr, water, strip;
const emptyVao = gl.createVertexArray();
// 城市由 tools/city.py 用 Blender 渲染；读取完成前先是空的天际线
function texture(src) {
  const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
  for (const [a, b] of [[gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.MIRRORED_REPEAT], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, a, b);
  const img = new Image();
  img.onload = () => {
    gl.bindTexture(gl.TEXTURE_2D, t); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
    gl.generateMipmap(gl.TEXTURE_2D); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  };
  img.onerror = () => toast('城市图片没有载入，刷新页面再试', 6000);
  img.src = src; return t;
}
const cityTex = texture('city.webp'), litTex = texture('city-lit.webp');
function resize() {
  W = innerWidth; H = innerHeight; dpr = Math.min(devicePixelRatio || 1, 2);
  for (const c of [canvas, ink]) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
  water = Math.max(H * .2, $('panel').offsetHeight + 14);
  strip = Math.max(H * .34, W / 5); // 图片是 4096×820，约 5:1
  drawInk();
}

/* ---------- 声音 ---------- */
let ac, out, noise, muted = false;
function wake() {
  if (!ac) {
    const AC = window.AudioContext || window.webkitAudioContext; if (!AC) return;
    ac = new AC(); out = ac.createDynamicsCompressor(); const v = ac.createGain(); v.gain.value = .7; out.connect(v).connect(ac.destination);
    noise = ac.createBuffer(1, ac.sampleRate * 2, ac.sampleRate);
    const d = noise.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  }
  if (ac.state !== 'running') ac.resume().catch(() => {});
}
function puff(type, from, to, dur, vol, x, delay = 0, attack = .005) {
  if (muted || !ac || ac.state !== 'running') return;
  const t = ac.currentTime + delay, s = ac.createBufferSource(), f = ac.createBiquadFilter(), g = ac.createGain();
  s.buffer = noise; f.type = type; f.Q.value = type === 'bandpass' ? 9 : .5;
  f.frequency.setValueAtTime(from, t); f.frequency.exponentialRampToValueAtTime(to, t + dur);
  g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(vol, t + attack); g.gain.exponentialRampToValueAtTime(.0001, t + dur);
  let end = s.connect(f).connect(g);
  if (ac.createStereoPanner) { const p = ac.createStereoPanner(); p.pan.value = Math.max(-1, Math.min(1, x / W * 1.4 - .7)); end = end.connect(p); }
  end.connect(out); s.start(t, Math.random()); s.stop(t + dur + .05);
}
const whistle = x => puff('bandpass', 700, 2600, 1, .09, x, 0, .2);
const boom = (x, v = 1) => { puff('lowpass', 520, 45, 1.5, .85 * v, x, .1); puff('highpass', 1800, 900, .25, .1 * v, x, .1); };
const crackle = x => { for (let i = 0; i < 14; i++) puff('highpass', 3500, 2500, .04, rand(.03, .1), x, rand(.9, 2)); };

/* ---------- 烟花 ---------- */
const live = [], flashes = [], queue = [];
let now = 0;
const later = (s, fn, tag) => queue.push({ at: now + s, fn, tag });

// parts: [vx, vy, r, g, b, 大小, 寿命]
function burst(x, y, parts, o = {}) {
  const data = new Float32Array(parts.length * 8);
  let life = 0;
  parts.forEach((p, i) => { data.set(p, i * 8); data[i * 8 + 7] = Math.random(); life = Math.max(life, p[6]); });
  const vao = gl.createVertexArray(), buf = gl.createBuffer();
  gl.bindVertexArray(vao); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
  [[2, 0], [3, 8], [3, 20]].forEach(([n, off], i) => { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, n, gl.FLOAT, false, 32, off); });
  const trail = calm ? 1 : o.trail || 10;
  live.push({ x, y, vao, buf, n: parts.length, born: now, end: now + life + trail * (o.dt || .02), drag: 1.9, grav: 95, hold: 0, dt: .02, spark: 1, ...o, trail });
}
function flash(x, y, c, power = 1) {
  if (calm) return;
  flashes.push({ x, y, c, power, born: now }); if (flashes.length > 6) flashes.shift();
}
function rise(x, y, c, fn) {
  if (calm) return fn();
  const T = 1.05, k = 2.2, x0 = x + rand(-50, 50), d = k / (1 - Math.exp(-k * T));
  burst(x0, water, [[(x - x0) * d, (y - water) * d, ...c.map(v => .5 + v * .5), 7, T]], { drag: k, grav: 0, trail: 26, dt: .014, spark: 0 });
  whistle(x); later(T, fn);
}
const S = () => Math.min(1.15, Math.max(.6, Math.min(W, H) / 800));
const KINDS = {
  牡丹(c, k) { return [ball(c, 260, 420 * k, 1.9)]; },
  双色(c, k) { return [ball(c, 210, 440 * k, 2), ball(pick(COLORS), 120, 210 * k, 1.8)]; },
  垂柳(c, k) { return [ball(salt ? c : SALTS[2].rgb, 170, 330 * k, 3.4, .5), { trail: 34, dt: .028, grav: 75, drag: 1.5 }]; },
  棕榈(c, k) {
    const a = []; for (let i = 0; i < 11; i++) { const t = i / 11 * 6.283 + rand(-.15, .15), v = rand(330, 420) * k;
      for (let j = 0; j < 7; j++) a.push([Math.cos(t) * v * (1 - j * .025), Math.sin(t) * v * (1 - j * .025) + 60, ...c, 9, rand(1.7, 2.2)]); }
    return [a, { trail: 26, dt: .024, grav: 130 }];
  },
  光环(c, k) {
    const a = ball(pick(COLORS), 70, 190 * k, 1.7), tilt = rand(-.6, .6), q = rand(.3, .6);
    for (let i = 0; i < 90; i++) { const t = i / 90 * 6.283, X = Math.cos(t) * 460 * k, Y = Math.sin(t) * 460 * k * q;
      a.push([X * Math.cos(tilt) - Y * Math.sin(tilt), X * Math.sin(tilt) + Y * Math.cos(tilt), ...c, 8, rand(1.8, 2.1)]); }
    return [a];
  },
  爱心(c, k) {
    const a = []; for (let i = 0; i < 170; i++) { const t = i / 170 * 6.283, v = (i % 2 ? 1 : .93) * 23 * k;
      a.push([16 * Math.sin(t) ** 3 * v, (13 * Math.cos(t) - 5 * Math.cos(2 * t) - 2 * Math.cos(3 * t) - Math.cos(4 * t) + 2) * v, ...c, 8, rand(2.1, 2.6)]); }
    return [a, { grav: 40, hold: .8 }];
  },
};
function ball(c, n, v, life, vary = .12) {
  const a = [];
  for (let i = 0; i < n; i++) { // 球壳投影到平面
    const z = rand(-1, 1), t = rand(0, 6.283), r = Math.sqrt(1 - z * z) * v * rand(1 - vary, 1);
    a.push([Math.cos(t) * r, Math.sin(t) * r, ...c, rand(6.5, 9), life * rand(.75, 1.1)]);
  }
  return a;
}
function shell(x, y, kind = pick(Object.keys(KINDS))) {
  const c = colour();
  rise(x, y, c, () => {
    const [parts, o] = KINDS[kind](c, S());
    burst(x, y, parts, o); flash(x, y, c); boom(x);
    if (kind === '垂柳' || kind === '牡丹') crackle(x);
  });
}
// 让每颗粒子刚好停在目标点上，悬停一阵再落下
function shape(x, y, pts, c, stay, size = 6) {
  const k = 3.4;
  burst(x, y, pts.map(([px, py]) => [px * k, py * k, ...c, size * rand(.85, 1.15), stay + rand(.7, 1.9)]), { drag: k, grav: 55, hold: stay, trail: 7, dt: .022 });
  flash(x, y, c, .8); boom(x, .7);
}
function glyph(ch, size) {
  const n = 160, c = document.createElement('canvas'); c.width = c.height = n;
  const g = c.getContext('2d', { willReadFrequently: true });
  g.font = `500 ${n * .84}px "PingFang SC","Noto Sans SC","Microsoft YaHei","WenQuanYi Zen Hei",sans-serif`;
  g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(ch, n / 2, n * .53);
  const d = g.getImageData(0, 0, n, n).data, a = [], step = Math.max(2.4, n / size * 2.7);
  for (let y = 0; y < n; y += step) for (let x = 0; x < n; x += step) {
    const X = Math.min(n - 1, x + rand(0, step * .5) | 0), Y = Math.min(n - 1, y + rand(0, step * .5) | 0);
    if (d[(Y * n + X) * 4 + 3] > 120) a.push([(X / n - .5) * size, (.5 - Y / n) * size]);
  }
  return a;
}
function write(text) {
  const chars = [...text.trim()].slice(0, 12); if (!chars.length) return;
  // 选能让字最大的行数
  const floor = water + strip * .7, area = { w: W * .92, h: H - 84 - floor }; // 楼群之上、标题之下
  let best = { size: 0 };
  for (let rows = 1; rows <= 4; rows++) {
    const cols = Math.ceil(chars.length / rows), size = Math.min(area.w / cols, area.h / rows, 250);
    if (size > best.size + 4) best = { size, cols, rows };
  }
  const { size, cols } = best, rows = Math.ceil(chars.length / cols), gap = .24, cy = floor + area.h / 2;
  const wait = calm ? 0 : gap;
  chars.forEach((ch, i) => {
    if (!ch.trim()) return;
    const row = i / cols | 0, inRow = Math.min(cols, chars.length - row * cols);
    const x = W / 2 + (i % cols - (inRow - 1) / 2) * size, y = cy + ((rows - 1) / 2 - row) * size;
    const c = SALTS[salt].rgb || COLORS[(i * 2 + (i / 3 | 0)) % COLORS.length], pts = glyph(ch, size * .94);
    later(i * wait, () => rise(x, y, c, () => shape(x, y, pts, c, 3.4 + (chars.length - 1 - i) * wait, Math.max(4.6, Math.min(7, size / 30)))), 'text');
  });
}

/* ---------- 手画 ---------- */
let drawing = false, strokes = [], stroke = null;
function drawInk() {
  pen.setTransform(dpr, 0, 0, dpr, 0, 0); pen.clearRect(0, 0, W, H);
  pen.lineCap = pen.lineJoin = 'round';
  for (const [w, s] of [[12, '#ff9a7a40'], [3, '#fff0d8']]) {
    pen.lineWidth = w; pen.strokeStyle = s;
    for (const l of strokes) { pen.beginPath(); pen.moveTo(...l[0]); for (const p of l) pen.lineTo(p[0], p[1] + .01); pen.stroke(); }
  }
}
function setDrawing(on) {
  drawing = on; strokes = []; stroke = null; drawInk();
  $('say').hidden = on; $('drawTip').hidden = $('clear').hidden = !on;
  $('mode').textContent = on ? '改用写字' : '改用手画';
  $('hint').textContent = on ? '在夜空中拖动，画什么都行' : '点夜空，放一发';
}
function fireDrawing() {
  const pts = [];
  for (const l of strokes) {
    pts.push(l[0]); let carry = 0;
    for (let i = 1; i < l.length; i++) {
      const [ax, ay] = l[i - 1], [bx, by] = l[i], d = Math.hypot(bx - ax, by - ay);
      let s = 3 - carry; for (; s <= d; s += 3) pts.push([ax + (bx - ax) * s / d, ay + (by - ay) * s / d]);
      carry = d - (s - 3);
    }
  }
  if (!pts.length) return toast('先在夜空中画点什么');
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]), mid = a => (a.reduce((m, v) => Math.min(m, v), 1e9) + a.reduce((m, v) => Math.max(m, v), -1e9)) / 2;
  const x = mid(xs), y = H - mid(ys), c = colour(), thin = Math.max(1, pts.length / 5000);
  const rel = []; for (let i = 0; i < pts.length; i += thin) { const p = pts[i | 0]; for (let j = 0; j < 2; j++) rel.push([p[0] - x + rand(-2, 2), H - p[1] - y + rand(-2, 2)]); }
  strokes = []; drawInk();
  rise(x, y, c, () => shape(x, y, rel, c, 3.4, 7));
}
canvas.addEventListener('pointerdown', e => {
  if (!e.isPrimary) return;
  wake(); $('say').blur();
  const y = H - e.clientY;
  if (drawing) { canvas.setPointerCapture(e.pointerId); stroke = [[e.clientX, Math.min(e.clientY, H - water)]]; strokes.push(stroke); drawInk(); }
  else shell(e.clientX, Math.max(y, water + (H - water) * .25));
});
canvas.addEventListener('pointermove', e => {
  if (!stroke || !e.isPrimary) return;
  const p = [e.clientX, Math.min(e.clientY, H - water)], q = stroke[stroke.length - 1];
  if (Math.hypot(p[0] - q[0], p[1] - q[1]) > 2) { stroke.push(p); drawInk(); }
});
for (const t of ['pointerup', 'pointercancel']) canvas.addEventListener(t, () => stroke = null);

/* ---------- 控件 ---------- */
$('salts').innerHTML = SALTS.map((s, i) => `<button type="button" data-i="${i}" aria-pressed="${!i}" style="--c:${s.css || `rgb(${s.rgb.map(v => v * 255 | 0)})`}"><i></i>${s.name}</button>`).join('');
$('salts').onclick = e => {
  const b = e.target.closest('button'); if (!b) return;
  salt = +b.dataset.i; for (const x of $('salts').children) x.setAttribute('aria-pressed', x === b);
};
// 链接里只用字母和数字：每个 UTF-16 码元写成 4 位十六进制
const encode = s => 't' + s.split('').map(c => c.charCodeAt(0).toString(16).padStart(4, '0')).join('');
const decode = h => /^#t([0-9a-f]{4}){1,24}$/.test(h) ? h.slice(2).match(/.{4}/g).map(x => String.fromCharCode(parseInt(x, 16))).join('') : '';
$('form').onsubmit = e => {
  e.preventDefault(); wake();
  if (drawing) return fireDrawing();
  const text = $('say').value.trim();
  if (!text) { toast('先写几个字'); return $('say').focus(); }
  if (matchMedia('(pointer:coarse)').matches) $('say').blur();
  try { history.replaceState(null, '', '#' + encode(text)); } catch { /* 部分内嵌环境不允许 */ }
  for (let i = queue.length; i--;) if (queue[i].tag === 'text') queue.splice(i, 1);
  for (const b of live) if (b.hold > 2) b.end = Math.min(b.end, now); // 清掉上一句
  write(text);
};
$('mode').onclick = () => setDrawing(!drawing);
$('clear').onclick = () => { strokes = []; drawInk(); };
$('mute').onclick = e => { muted = !muted; e.target.setAttribute('aria-pressed', muted); e.target.textContent = muted ? '打开声音' : '静音'; if (!muted) wake(); };
let showEnd = 0;
function stopShow() { for (let i = queue.length; i--;) if (queue[i].tag === 'show') queue.splice(i, 1); showEnd = 0; $('show').textContent = '连放一轮'; }
$('show').onclick = () => {
  wake(); if (showEnd) return stopShow();
  const y = () => water + (H - water) * rand(.42, .85), at = (t, x, k) => later(t, () => shell(W * x, y(), k), 'show');
  for (let i = 0; i < 12; i++) at(i * .75, rand(.12, .88));
  for (let i = 0; i < 5; i++) at(9.6 + i * .2, .14 + i * .18, '棕榈');
  for (let i = 0; i < 5; i++) at(12 + i * .2, .86 - i * .18, '光环');
  for (let i = 0; i < 9; i++) at(14.5 + i * .22, rand(.1, .9), i % 3 ? '双色' : '牡丹');
  for (let i = 0; i < 4; i++) at(17.4, .17 + i * .22, '垂柳');
  later(20, stopShow, 'show'); showEnd = 1; $('show').textContent = '停下';
};
if (window.self === window.top) {
  $('share').hidden = false;
  $('share').onclick = async () => {
    const text = $('say').value.trim(), url = location.href.split('#')[0] + (text ? '#' + encode(text) : '');
    try { await navigator.clipboard.writeText(url); toast('链接已复制，对方打开就会看到这句话'); } catch { toast(url, 8000); }
  };
}

/* ---------- 主循环 ---------- */
function drawBursts(mirror) {
  const { p, u } = sparks; gl.useProgram(p);
  gl.uniform2f(u.uRes, W, H); gl.uniform1f(u.uDpr, dpr); gl.uniform1f(u.uWater, water); gl.uniform1f(u.uTime, now); gl.uniform1f(u.uMirror, mirror);
  for (const b of live) {
    gl.bindVertexArray(b.vao);
    gl.uniform2f(u.uOrigin, b.x, b.y); gl.uniform1f(u.uAge, now - b.born); gl.uniform1f(u.uDrag, b.drag); gl.uniform1f(u.uGrav, b.grav);
    gl.uniform1f(u.uHold, b.hold); gl.uniform1f(u.uDt, b.dt); gl.uniform1f(u.uTrail, b.trail); gl.uniform1f(u.uSpark, calm ? 0 : b.spark);
    gl.drawArraysInstanced(gl.POINTS, 0, b.n, b.trail);
  }
}
function drawScene(part) {
  const { p, u } = scene; gl.useProgram(p); gl.bindVertexArray(emptyVao);
  gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, litTex); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, cityTex);
  gl.uniform1i(u.uCity, 0); gl.uniform1i(u.uLit, 1); gl.uniform2f(u.uStrip, strip * 4096 / 820, strip);
  gl.uniform2f(u.uRes, W, H); gl.uniform1f(u.uDpr, dpr); gl.uniform1f(u.uWater, water); gl.uniform1f(u.uTime, calm ? 0 : now); gl.uniform1f(u.uPart, part);
  const pos = new Float32Array(18).fill(1), col = new Float32Array(18);
  flashes.forEach((f, i) => { const a = Math.exp(-(now - f.born) * 2.6) * .24 * f.power; pos.set([f.x, f.y, Math.min(W, H) * .5], i * 3); col.set(f.c.map(v => v * a), i * 3); });
  gl.uniform3fv(u.uFlashPos, pos); gl.uniform3fv(u.uFlashCol, col);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
}
let last = 0;
function frame(ms) {
  now += Math.min(.05, (ms - last) / 1000 || 0); last = ms;
  for (let i = 0; i < queue.length;) if (queue[i].at <= now) queue.splice(i, 1)[0].fn(); else i++;
  for (let i = live.length; i--;) if (live[i].end <= now) { gl.deleteVertexArray(live[i].vao); gl.deleteBuffer(live[i].buf); live.splice(i, 1); }
  gl.viewport(0, 0, canvas.width, canvas.height);
  gl.disable(gl.BLEND); drawScene(0);
  gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); drawBursts(0);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); drawScene(1);
  gl.enable(gl.SCISSOR_TEST); gl.scissor(0, 0, canvas.width, Math.round(water * dpr));
  gl.blendFunc(gl.ONE, gl.ONE); drawBursts(1); gl.disable(gl.SCISSOR_TEST);
  requestAnimationFrame(frame);
}
canvas.addEventListener('webglcontextlost', () => toast('画面中断了，刷新页面就能继续', 0));
addEventListener('resize', resize);
addEventListener('hashchange', () => { const t = decode(location.hash); if (t) { $('say').value = t; write(t); } });
resize();
$('say').value = decode(location.hash) || '新年快乐';
later(.5, () => write($('say').value), 'text');
requestAnimationFrame(frame);
}
