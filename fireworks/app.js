// 坐标以人眼为原点，单位是米：x 向右，y 向上，z 向江对岸。水面在 y = -5.6。
'use strict';
{
const $ = id => document.getElementById(id);
const rand = (a, b) => a + Math.random() * (b - a);
const pick = a => a[Math.random() * a.length | 0];
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const DEG = Math.PI / 180, calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const D = 230;       // 烟花船离岸的距离
const WATER = -5.6;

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
  ['aVel', 'aCol', 'aMisc'].forEach((n, i) => gl.bindAttribLocation(p, i, n));
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
  const u = {};
  for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
    const n = gl.getActiveUniform(p, i).name; u[n.replace('[0]', '')] = gl.getUniformLocation(p, n);
  }
  return { p, u };
}


// 位置全由公式算出：空气阻力 + 重力。尾迹是同一颗星稍早经过的地方。
const MOTION = `
in vec3 aVel, aCol, aMisc; // misc: 大小, 寿命, 随机数
uniform vec3 uOrigin, uR, uU, uF; uniform vec2 uTan, uView;
uniform float uAge, uDrag, uGrav, uHold, uTrail, uPx, uPano, uTime, uSpark, uEmber;
out vec4 vCol; out vec2 vUv;
vec3 at(float t){
  float f = max(t-uHold*(.92+.16*aMisc.z), 0.);
  vec3 p = uOrigin + aVel*(1.-exp(-uDrag*t))/uDrag;
  p.y -= uGrav*(f-(1.-exp(-uDrag*f))/uDrag)/uDrag;
  p.x += .35*f*f*.5; // 一点江风
  return p + .12*vec3(sin(uTime*3.+aMisc.z*40.), cos(uTime*2.6+aMisc.z*70.), 0.)*smoothstep(.5,1.5,t);
}
vec4 proj(vec3 p){
  if(uPano > .5) return vec4(atan(p.x,p.z)/1.5708, (atan(p.y,length(p.xz))+.0873)/.698-1., 0., 1.);
  return vec4(dot(p,uR)/uTan.x, dot(p,uU)/uTan.y, 0., dot(p,uF));
}
float shine(float t){
  float k = t/aMisc.y; if(t < 0. || k > 1.) return 0.;
  float tw = mix(1., .25+1.1*step(.5,fract(aMisc.z*17.+uTime*(5.+aMisc.z*7.))), uSpark*smoothstep(.45,.75,k));
  return (1.-smoothstep(.55,1.,k))*tw;
}
`;
const heads = program(MOTION + `
void main(){
  float a = shine(uAge); vec3 p = at(uAge);
  gl_Position = vec4(2.,2.,0.,1.); gl_PointSize = 1.; vCol = vec4(0.); vUv = vec2(0.);
  if(a <= 0. || p.y < -5.6) return;
  gl_Position = proj(p);
  float hot = exp(-uAge*2.6);
  gl_PointSize = max(aMisc.x*uPx*(1.+1.5*hot), 1.5);
  vCol = vec4(mix(aCol, vec3(1.,.96,.9), .75*hot), a*(1.+hot));
}`, `
in vec4 vCol; in vec2 vUv; out vec4 o;
void main(){ vec2 q = gl_PointCoord*2.-1.; float r = dot(q,q); if(r > 1.) discard;
  float core = exp(-r*26.), halo = .24*exp(-r*4.)*(1.-r);
  o = vec4((mix(vCol.rgb,vec3(1.),.55)*core*2.+vCol.rgb*halo)*vCol.a, 0.); }`);
const SEG = 16;
const trails = program(MOTION + `
void main(){
  float i = float(gl_VertexID/2)/${SEG - 1}., side = float(gl_VertexID%2)*2.-1., t = uAge-i*uTrail;
  gl_Position = vec4(2.,2.,0.,1.); vCol = vec4(0.); vUv = vec2(side,i);
  if(uAge-uTrail > aMisc.y) return;
  t = clamp(t, 0., aMisc.y);
  vec3 p = at(t); vec4 a = proj(p), b = proj(at(t+.02));
  vec2 dir = (b.xy/b.w-a.xy/a.w)*uView; float l = length(dir); dir = l > 1e-4 ? dir/l : vec2(0.,1.);
  float w = max(aMisc.x*uPx*.13*(1.-.45*i), .8);
  a.xy += vec2(-dir.y,dir.x)*side*w/uView*2.*a.w;
  gl_Position = a;
  float al = shine(t)*pow(1.-i,1.6)*step(-5.6,p.y);
  vCol = vec4(mix(mix(aCol, vec3(1.,.5,.16), uEmber*smoothstep(0.,.5,i)), vec3(1.,.95,.88), .7*exp(-t*3.)*(1.-i)), al*.9);
}`, `
in vec4 vCol; in vec2 vUv; out vec4 o;
void main(){ o = vec4(vCol.rgb*vCol.a*(1.-vUv.x*vUv.x), 0.); }`);

const COMMON = `
uniform vec3 uR, uU, uF; uniform vec2 uTan, uView; uniform float uTime, uPxAng, uShow;
uniform sampler2D uTex, uLit, uFx, uWet;
uniform vec2 uFlashPos[6]; uniform vec3 uFlashCol[6]; uniform vec4 uPuff[10];
out vec4 o;
const float DEG = .0174533;
float h(vec2 p){ vec3 q = fract(vec3(p.xyx)*.1031); q += dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }
float n(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.-2.*f);
  return mix(mix(h(i),h(i+vec2(1,0)),f.x), mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x), f.y); }
float fbm(vec2 p){ float a = .5, s = 0.; for(int i=0;i<5;i++){ s += a*n(p); p = mat2(1.6,1.2,-1.2,1.6)*p+17.; a *= .5; } return s; }
vec2 ang(vec3 d){ return vec2(atan(d.x,d.z), atan(d.y,length(d.xz))); }
vec3 ray(){ vec2 q = gl_FragCoord.xy/uView*2.-1.; return normalize(uF+uR*q.x*uTan.x+uU*q.y*uTan.y); }
vec3 fx(vec2 a, float lod){ return textureLod(uFx, vec2(a.x/3.14159+.5, (a.y+.0873)/1.396), lod).rgb; }
vec3 bloom(vec2 a){ return fx(a,3.)*.16+fx(a,4.5)*.3+fx(a,6.)*.34; }
vec3 lit(vec3 l){ vec3 c = vec3(0.); // 三个方位预渲染的光，按烟花所在方位混合
  for(int i=0;i<6;i++){ float x = clamp(uFlashPos[i].x/.7,-1.,1.); c += uFlashCol[i]*dot(l*l, vec3(max(-x,0.),1.-abs(x),max(x,0.))); } return c; }
vec3 grain(vec3 c){ float g = h(gl_FragCoord.xy+fract(uTime)*vec2(311.,173.))-.5; return c+g*(.022+.02*sqrt(max(c,0.))); }
float vig(){ vec2 q = gl_FragCoord.xy/uView*2.-1.; return 1.-.2*dot(q,q)*.6; }
`;
const FULL = `void main(){ vec2 p = vec2((gl_VertexID<<1)&2, gl_VertexID&2); gl_Position = vec4(p*2.-1.,0.,1.); }`;
// 远景：天空、烟、对岸、江水
const far = program(FULL, COMMON + `
vec3 dusk(float e){
  float y = clamp(e/1.0472,0.,1.);
  vec3 c = mix(vec3(.47,.36,.42), vec3(.27,.25,.40), smoothstep(0.,.32,y));
  return mix(c, vec3(.075,.10,.215), smoothstep(.12,.85,y))*.8;
}
vec4 city(vec2 a, float lod){
  vec2 uv = vec2(a.x/(150.*DEG)+.5, (35.*DEG-a.y)/(37.5*DEG));
  if(uv.y < 0. || uv.y > 1.) return vec4(0.);
  vec4 b = textureLod(uTex, uv, lod);
  b.rgb += lit(textureLod(uLit, uv, max(lod-1.,0.)).rgb)*1.5*b.a;
  return b;
}
vec3 sky(vec3 d, vec2 a){
  vec3 c = dusk(a.y);
  vec2 q = d.xz/(max(d.y,0.)+.22);
  float cl = smoothstep(.42,.78, fbm(q*vec2(.9,1.5)+vec2(uTime*.004,3.)));
  c = mix(c, c*.7+vec3(.075,.055,.07)*exp(-a.y*1.5), cl*.8);
  vec2 g = a/.006, id = floor(g); float s = h(id);
  vec2 off = vec2(h(id+3.),h(id+9.))*.6+.2; float sd = length(g-id-off)*.006/uPxAng;
  c += step(.992,s)*exp(-sd*sd*1.4)*(.08+.5*h(id+5.)*h(id+5.))*smoothstep(.2,.7,a.y)*(1.-cl);
  // 火药烟: 一团团飘着，被后来的烟花照亮
  float sm = 0.; for(int i=0;i<10;i++){ vec2 e = (a-uPuff[i].xy)/uPuff[i].z; sm += uPuff[i].w*exp(-dot(e,e)*1.6); }
  vec3 fl = vec3(0.); for(int i=0;i<6;i++){ vec2 e = (a-uFlashPos[i])/.34; fl += uFlashCol[i]*exp(-dot(e,e)); }
  if(sm > .01){ float f = fbm(a*9.+vec2(-uTime*.03,uTime*.015)); sm = clamp(sm,0.,1.3)*smoothstep(.22,.75,f); c = mix(c, vec3(.17,.155,.19)+fl*.75, clamp(sm*.5,0.,.7)); }
  return c + fl*.10;
}
void main(){
  vec3 d = ray(); vec2 a = ang(d); float lod = log2(max(uPxAng/(150.*DEG/4096.),1.));
  vec3 c;
  if(d.y >= 0.) c = sky(d,a);
  else {
    float t = 5.6/max(-d.y,.004); vec2 p = d.xz*t;
    float foot = t*uPxAng/max(-d.y,.03)*.6, f = .11, amp = .034, lost = .00002; vec2 sl = vec2(0.);
    for(int i=0;i<6;i++){
      float w = 1.-smoothstep(.2,.8,f*foot); vec2 q = p*f*vec2(1.,1.35)+uTime*vec2(.13,-.24)*(1.+float(i)*.45)+float(i)*13.7;
      if(w > 0.) sl += w*amp*(vec2(n(q),n(q+31.7))*2.-1.); lost += (1.-w)*amp*amp*.4; f *= 2.05; amp *= .92;
    }
    vec3 nn = normalize(vec3(-sl.x,1.,-sl.y)), r = reflect(d,nn); float sg = sqrt(lost)*1.7;
    vec3 acc = vec3(0.); float jit = h(gl_FragCoord.xy+fract(uTime)*97.)-.5;
    for(int j=0;j<8;j++){
      float k = (float(j)-3.5+jit)/3.5; vec3 e = r; e.y = abs(e.y+k*sg*2.)+.001; e.x += (jit*.5)*sg*.4; vec2 b = ang(normalize(e));
      vec4 ct = city(b, lod+1.3); acc += dusk(b.y)*(1.-ct.a)+ct.rgb*(1.+1.6*dot(ct.rgb,vec3(.33)))+fx(b,1.2)*3.+bloom(b)*1.6;
    }
    acc /= 8.;
    float F = .02+.98*pow(1.-clamp(dot(-d,nn),0.,1.),5.);
    c = mix(vec3(.012,.02,.034), acc, clamp(F*1.15+.1,0.,.92));
    c = mix(c, dusk(0.)*.62, smoothstep(300.,1800.,t)*.35);
  }
  vec4 ct = city(a,lod); c = c*(1.-ct.a)+ct.rgb;
  c += bloom(a);
  o = vec4(grain(c)*vig()*uShow,1.);
}`);
// 近景：步道、栏杆、人、树
const near = program(FULL, COMMON + `
void main(){
  vec3 d = ray(); vec2 a = ang(d); vec2 uv = vec2(a.x/(150.*DEG)+.5, .5-a.y/(120.*DEG));
  if(uv.y < 0. || uv.y > 1.){ o = vec4(0.); return; }
  float lod = log2(max(uPxAng/(150.*DEG/3072.),1.));
  vec4 b = textureLod(uTex,uv,lod); if(b.a < .003){ o = vec4(0.); return; }
  float lum = dot(b.rgb,vec3(.33)); // 人眼对着亮处时，身边会暗下去
  vec3 c = b.rgb*mix(.42,1.,smoothstep(.45,.85,lum)) + lit(textureLod(uLit,uv,max(lod-1.,0.)).rgb)*1.05*b.a;
  float wet = textureLod(uWet,uv,0.).r;
  if(d.y < 0. && wet > .02){ // 水洼里的烟花
    vec2 g = d.xz*(1.6/-d.y); float w = n(g*9.+uTime*.3)-.5; vec2 m = vec2(a.x+w*.006, -a.y+w*.012);
    c += wet*(fx(m,.5)*.5+bloom(m)*.4)*b.a;
  }
  o = vec4(grain(c)*vig()*uShow, b.a);
}`);

let W, H, dpr, quality = 1, tx, ty, view, base, ready = 0;
const emptyVao = gl.createVertexArray();
// 场景由 tools/ 里的 Blender 脚本渲染
function texture(src, mip = true) {
  const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
  for (const [a, b] of [[gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, a, b);
  const img = new Image();
  img.onload = () => {
    gl.bindTexture(gl.TEXTURE_2D, t); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
    if (mip) { gl.generateMipmap(gl.TEXTURE_2D); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); }
    if (++ready === 5) begin();
  };
  img.onerror = () => toast('画面没有载入，刷新页面再试', 0);
  img.src = src; return t;
}
const tex = { city: texture('city.webp'), cityLit: texture('city-lit.webp'), near: texture('near.webp'), nearLit: texture('near-lit.webp'), wet: texture('near-wet.webp', false) };
// 把烟花另画一份全景小图，供江面、水洼反射和光晕使用
const FW = 1024, FH = 512, fxTex = gl.createTexture(), fbo = gl.createFramebuffer();
gl.bindTexture(gl.TEXTURE_2D, fxTex); gl.texStorage2D(gl.TEXTURE_2D, 10, gl.RGBA8, FW, FH);
gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
for (const a of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, a, gl.CLAMP_TO_EDGE);
gl.bindFramebuffer(gl.FRAMEBUFFER, fbo); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, fxTex, 0); gl.bindFramebuffer(gl.FRAMEBUFFER, null);

/* ---------- 眼睛 ---------- */
const look = { yaw: 0, pitch: 0 }, goal = { yaw: 0, pitch: 0 }; let home;
function basis(yaw, pitch) {
  const a = Math.sin(yaw), b = Math.cos(yaw), c = Math.sin(pitch), d = Math.cos(pitch);
  return { yaw, r: [b, 0, -a], u: [-a * c, d, -b * c], f: [a * d, c, b * d] };
}
// 屏幕上的一点对应江面上空哪里 (depth 为水平距离)
function toWorld(px, py, b = view, depth = D) {
  const x = (px / W * 2 - 1) * tx, y = (1 - py / H * 2) * ty;
  const d = [0, 1, 2].map(i => b.f[i] + b.r[i] * x + b.u[i] * y);
  const k = depth / Math.max(.05, d[0] * Math.sin(b.yaw) + d[2] * Math.cos(b.yaw));
  return d.map(v => v * k);
}
const angles = p => [Math.atan2(p[0], p[2]), Math.atan2(p[1], Math.hypot(p[0], p[2]))];
function limit(g) {
  const h = Math.atan(tx), v = Math.atan(ty), m = Math.max(0, 74 * DEG - h);
  g.yaw = clamp(g.yaw, -m, m); g.pitch = clamp(g.pitch, -59 * DEG + v, 78 * DEG - v);
}
function resize() {
  W = innerWidth; H = innerHeight; dpr = Math.max(1, Math.min(devicePixelRatio || 1, 2) * quality);
  canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
  const id = Math.min(devicePixelRatio || 1, 2); ink.width = W * id; ink.height = H * id; ink.k = id;
  ty = Math.tan(31 * DEG); tx = ty * W / H;
  if (tx < .45) { tx = .45; ty = tx * H / W; }
  if (tx > 1.25) { tx = 1.25; ty = tx * H / W; }
  home = { yaw: W < H ? -8 * DEG : 0, pitch: (W < H ? 14 : 12) * DEG }; limit(home); limit(goal);
  base = basis(home.yaw, home.pitch); drawInk();
}

/* ---------- 声音 ---------- */
let ac, out, noise, muted = false;
const FAR = D / 340; // 声音要走半秒多才到
function wake() {
  if (!ac) {
    const AC = window.AudioContext || window.webkitAudioContext; if (!AC) return;
    ac = new AC(); out = ac.createGain(); out.gain.value = muted ? 0 : .8; const c = ac.createDynamicsCompressor(); out.connect(c).connect(ac.destination);
    noise = ac.createBuffer(1, ac.sampleRate * 3, ac.sampleRate);
    const d = noise.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    // 江水拍岸 + 远处城市的低鸣
    for (const [type, f, vol, rate, depth] of [['bandpass', 480, .022, .23, .016], ['bandpass', 900, .009, .37, .008], ['lowpass', 130, .06, .05, .01]]) {
      const s = ac.createBufferSource(), q = ac.createBiquadFilter(), g = ac.createGain(), l = ac.createOscillator(), lg = ac.createGain();
      s.buffer = noise; s.loop = true; q.type = type; q.frequency.value = f; q.Q.value = .7; g.gain.value = vol; l.frequency.value = rate; lg.gain.value = depth;
      l.connect(lg).connect(g.gain); s.connect(q).connect(g).connect(out); s.start(0, Math.random() * 2); l.start();
    }
  }
  if (ac.state !== 'running') ac.resume().catch(() => {});
}
function puff(type, from, to, dur, vol, pan, delay = 0, attack = .005) {
  if (muted || !ac || ac.state !== 'running') return;
  const t = ac.currentTime + delay, s = ac.createBufferSource(), f = ac.createBiquadFilter(), g = ac.createGain();
  s.buffer = noise; f.type = type; f.Q.value = type === 'bandpass' ? 9 : .5;
  f.frequency.setValueAtTime(from, t); f.frequency.exponentialRampToValueAtTime(to, t + dur);
  g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(vol, t + attack); g.gain.exponentialRampToValueAtTime(.0001, t + dur);
  let end = s.connect(f).connect(g);
  if (ac.createStereoPanner) { const p = ac.createStereoPanner(); p.pan.value = clamp(pan, -.9, .9); end = end.connect(p); }
  end.connect(out); s.start(t, Math.random()); s.stop(t + dur + .05);
}
const side = p => Math.sin(Math.atan2(p[0], p[2]) - look.yaw) * 1.1;
const whistle = p => puff('bandpass', 600, 2100, 1.3, .05, side(p), FAR, .3);
function boom(p, v = 1) {
  const s = side(p);
  puff('lowpass', 420, 38, 1.9, 1.1 * v, s, FAR); puff('highpass', 1500, 700, .16, .1 * v, s, FAR);
  puff('lowpass', 210, 50, 1.8, .3 * v, -s * .6, FAR + .75, .06); puff('lowpass', 140, 45, 2.4, .16 * v, s * .3, FAR + 1.5, .15); // 楼群的回声
}
const crackle = p => { for (let i = 0; i < 26; i++) puff('highpass', 3200, 2200, .035, rand(.015, .06), side(p) + rand(-.3, .3), FAR + rand(1.1, 2.6)); };

/* ---------- 烟花 ---------- */
const live = [], flashes = [], smokes = [], queue = [];
let now = 0;
const later = (s, fn, tag) => queue.push({ at: now + s, fn, tag });

// parts: [vx, vy, vz, r, g, b, 大小, 寿命]
function burst(o, parts, opt = {}) {
  const data = new Float32Array(parts.length * 9); let life = 0;
  parts.forEach((p, i) => { data.set(p, i * 9); data[i * 9 + 8] = Math.random(); life = Math.max(life, p[7]); });
  const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
  const vaos = [0, 1].map(div => {
    const v = gl.createVertexArray(); gl.bindVertexArray(v);
    for (let i = 0; i < 3; i++) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 36, i * 12); gl.vertexAttribDivisor(i, div); }
    return v;
  });
  const b = { o, vaos, buf, n: parts.length, born: now, drag: 1.25, grav: 8, hold: 0, trail: .35, spark: 1, ember: 0, ...opt };
  b.end = now + life + b.trail; live.push(b);
}
function flash(p, c, power = 1) {
  const [x, y] = angles(p);
  if (!calm) { flashes.push({ x, y, c, power, born: now }); if (flashes.length > 6) flashes.shift(); }
  smokes.push({ x: x + rand(-.03, .03), y: y - .02, r: rand(.13, .2), d: Math.min(1, power), born: now }); if (smokes.length > 10) smokes.shift();
}
function rise(p, c, fn) {
  if (calm) return fn();
  const T = 1.55, k = 1.5, o = [p[0] * .97 + rand(-8, 8), WATER + 1, p[2]], q = k / (1 - Math.exp(-k * T));
  burst(o, [[...p.map((v, i) => (v - o[i]) * q), 1, .72, .42, 7, T]], { drag: k, grav: 0, trail: .5, spark: 0, ember: 1 });
  whistle(p); later(T, fn);
}
function ball(c, n, r, life, vary = .1, size = 9) { // r: 炸开半径(米)
  const a = [], v = r * 1.25;
  for (let i = 0; i < n; i++) {
    const z = 1 - 2 * (i + .5) / n, t = i * 2.39996 + rand(-.12, .12), q = Math.sqrt(1 - z * z), s = v * rand(1 - vary, 1 + vary * .3);
    a.push([Math.cos(t) * q * s, z * s, Math.sin(t) * q * s, ...c, size * rand(.8, 1.15), life * rand(.82, 1.08)]);
  }
  return a;
}
const spin = (x, y, a, b) => { const X = x * Math.cos(b) - y * Math.sin(b), Y = x * Math.sin(b) + y * Math.cos(b); return [X, Y * Math.sin(a), Y * Math.cos(a)]; };
const GOLD = SALTS[2].rgb;
const KINDS = {
  牡丹: c => [[...ball(c, 330, 62, 2.6), ...ball(pick(COLORS), 70, 24, 2)], { trail: .32 }],
  菊花: c => [ball(c, 300, 70, 3, .06, 8), { trail: .95, ember: .55 }],
  双层: c => [[...ball(c, 260, 66, 2.7), ...ball(pick(COLORS), 150, 38, 2.5)], { trail: .4 }],
  垂柳: c => [ball(salt ? c : GOLD, 210, 60, 5.2, .35, 7), { trail: 1.9, grav: 9.5, drag: 1.05, ember: 1 }],
  棕榈: c => {
    const a = []; for (let i = 0; i < 15; i++) { const [x, y, z] = ball(c, 15, 74, 1, .05)[i]; for (let j = 0; j < 8; j++) a.push([x * (1 - j * .02) + rand(-1.5, 1.5), Math.abs(y) * .8 + 16 + rand(-1.5, 1.5), z + rand(-1.5, 1.5), ...c, 11, rand(2.8, 3.5)]); }
    return [a, { trail: 1.15, grav: 12, ember: .8 }];
  },
  光环: c => {
    const a = ball(pick(COLORS), 110, 32, 2.5), t = rand(.3, .9), s = rand(-.6, .6);
    for (let i = 0; i < 110; i++) { const q = i / 110 * 6.283; a.push([...spin(Math.cos(q) * 92, Math.sin(q) * 92, t, s), ...c, 10, rand(2.5, 2.9)]); }
    return [a, { trail: .4 }];
  },
};
function shell(p, kind = pick(Object.keys(KINDS))) {
  const c = colour();
  rise(p, c, () => {
    const [parts, o] = KINDS[kind](c);
    burst(p, parts, o); flash(p, c); boom(p);
    if (kind === '垂柳' || kind === '菊花') crackle(p);
  });
}
// 每颗星刚好停在目标点上，悬停一阵再落下。pts 是屏幕坐标
function shape(sx, sy, pts, c, stay, size, b) {
  const k = 2.6, o = toWorld(sx, sy, b);
  burst(o, pts.map(([x, y]) => { const q = toWorld(x, y, b); return [...q.map((v, i) => (v - o[i]) * k), ...c, size * rand(.85, 1.2), stay + rand(.8, 2.2)]; }), { drag: k, grav: 6, hold: stay, trail: .16 });
  flash(o, c, .7); boom(o, .7);
}
function glyph(ch, size) {
  const n = 160, c = document.createElement('canvas'); c.width = c.height = n;
  const g = c.getContext('2d', { willReadFrequently: true });
  g.font = `500 ${n * .84}px "PingFang SC","Noto Sans SC","Microsoft YaHei","WenQuanYi Zen Hei",sans-serif`;
  g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(ch, n / 2, n * .53);
  const d = g.getImageData(0, 0, n, n).data, a = [], step = Math.max(2.4, n / size * 2.8);
  for (let y = 0; y < n; y += step) for (let x = 0; x < n; x += step) {
    const X = Math.min(n - 1, x + rand(0, step * .6) | 0), Y = Math.min(n - 1, y + rand(0, step * .6) | 0);
    if (d[(Y * n + X) * 4 + 3] > 120) a.push([(X / n - .5) * size, (Y / n - .5) * size]);
  }
  return a;
}
function write(text, turn = true) {
  const chars = [...text.trim()].slice(0, 12); if (!chars.length) return;
  if (turn) Object.assign(goal, home); // 抬头看向江面上空
  const b = base, low = H / 2 * (1 - Math.tan(13 * DEG - home.pitch) / ty), top = 78;
  const area = { w: W * .9, h: Math.max(120, low - top) }; let best = { size: 0 };
  for (let rows = 1; rows <= 4; rows++) {
    const cols = Math.ceil(chars.length / rows), size = Math.min(area.w / cols, area.h / rows, 260);
    if (size > best.size + 4) best = { size, cols };
  }
  const { size, cols } = best, rows = Math.ceil(chars.length / cols), wait = calm ? 0 : .26;
  chars.forEach((ch, i) => {
    if (!ch.trim()) return;
    const row = i / cols | 0, inRow = Math.min(cols, chars.length - row * cols);
    const x = W / 2 + (i % cols - (inRow - 1) / 2) * size, y = top + area.h / 2 + (row - (rows - 1) / 2) * size;
    const c = SALTS[salt].rgb || COLORS[(i * 2 + (i / 3 | 0)) % COLORS.length], pts = glyph(ch, size * .94).map(p => [p[0] + x, p[1] + y]);
    later(i * wait, () => rise(toWorld(x, y, b), c, () => shape(x, y, pts, c, 3.8 + (chars.length - 1 - i) * wait, clamp(size / 21, 5.5, 9), b)), 'text');
  });
}

/* ---------- 手势：转头、点放、手画 ---------- */
let drawing = false, strokes = [], stroke = null, grab = null, turned = false;
function drawInk() {
  pen.setTransform(ink.k, 0, 0, ink.k, 0, 0); pen.clearRect(0, 0, W, H); pen.lineCap = pen.lineJoin = 'round';
  for (const [w, s] of [[12, '#ff9a5a38'], [3, '#fff0d8']]) {
    pen.lineWidth = w; pen.strokeStyle = s;
    for (const l of strokes) { pen.beginPath(); pen.moveTo(...l[0]); for (const p of l) pen.lineTo(p[0], p[1] + .01); pen.stroke(); }
  }
}
const HINT = '拖动看四周，点天空放一发';
function setDrawing(on) {
  drawing = on; strokes = []; stroke = null; drawInk();
  $('say').hidden = on; $('drawTip').hidden = $('clear').hidden = !on;
  $('mode').textContent = on ? '改用写字' : '改用手画'; $('hint').textContent = on ? '在天上拖动，画什么都行' : HINT;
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
  if (!pts.length) return toast('先在天上画点什么');
  let a = [1e9, 1e9], z = [-1e9, -1e9]; for (const p of pts) for (const i of [0, 1]) { a[i] = Math.min(a[i], p[i]); z[i] = Math.max(z[i], p[i]); }
  const x = (a[0] + z[0]) / 2, y = (a[1] + z[1]) / 2, c = colour(), b = view, thin = Math.max(1, pts.length / 5000), all = [];
  for (let i = 0; i < pts.length; i += thin) for (let j = 0; j < 2; j++) all.push([pts[i | 0][0] + rand(-2, 2), pts[i | 0][1] + rand(-2, 2)]);
  strokes = []; drawInk(); rise(toWorld(x, y, b), c, () => shape(x, y, all, c, 3.8, 8, b));
}
canvas.addEventListener('pointerdown', e => {
  if (!e.isPrimary) return;
  wake(); $('say').blur(); try { canvas.setPointerCapture(e.pointerId); } catch { /* 指针已松开 */ }
  if (drawing) { stroke = [[e.clientX, e.clientY]]; strokes.push(stroke); drawInk(); }
  else grab = { x: e.clientX, y: e.clientY, yaw: goal.yaw, pitch: goal.pitch, moved: false };
});
canvas.addEventListener('pointermove', e => {
  if (!e.isPrimary) return;
  if (stroke) { const p = [e.clientX, e.clientY], q = stroke[stroke.length - 1]; if (Math.hypot(p[0] - q[0], p[1] - q[1]) > 2) { stroke.push(p); drawInk(); } }
  if (grab) {
    const dx = e.clientX - grab.x, dy = e.clientY - grab.y; if (Math.hypot(dx, dy) > 8) grab.moved = true;
    if (grab.moved) { turned = true; goal.yaw = grab.yaw - dx / W * 2 * Math.atan(tx); goal.pitch = grab.pitch + dy / H * 2 * Math.atan(ty); limit(goal); }
  }
});
canvas.addEventListener('pointerup', e => {
  if (e.isPrimary && grab && !grab.moved) {
    const p = toWorld(e.clientX, e.clientY); p[1] = clamp(p[1], 55, 260); shell(p);
  }
  if (e.isPrimary) stroke = grab = null;
});
canvas.addEventListener('pointercancel', () => stroke = grab = null);
addEventListener('keydown', e => {
  const s = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key];
  if (s && e.target !== $('say')) { goal.yaw += s[0] * .12; goal.pitch += s[1] * .08; limit(goal); }
});
// 手机可以直接举起来转着看
let tilt = null;
function onTilt(e) {
  if (e.alpha === null || W > H) return;
  if (tilt && !grab && !drawing) {
    let da = e.alpha - tilt[0]; da -= Math.round(da / 360) * 360;
    if (Math.abs(da) < 20) goal.yaw -= da * DEG; goal.pitch += (e.beta - tilt[1]) * DEG; limit(goal);
  }
  tilt = [e.alpha, e.beta];
}
if (window.self === window.top && 'DeviceOrientationEvent' in window && matchMedia('(pointer:coarse)').matches) {
  $('gyro').hidden = false;
  $('gyro').onclick = async () => {
    try {
      if (DeviceOrientationEvent.requestPermission && await DeviceOrientationEvent.requestPermission() !== 'granted') throw 0;
      addEventListener('deviceorientation', onTilt); $('gyro').hidden = true; toast('举起手机，转着看');
    } catch { toast('没有拿到动作感应权限，可以用手指拖动'); }
  };
}

/* ---------- 控件 ---------- */
// 几秒不动，界面就淡出，只留下现场
let idle; function stir() { document.body.classList.remove('idle'); clearTimeout(idle); idle = setTimeout(() => { if (document.activeElement !== $('say') && !drawing) document.body.classList.add('idle'); }, 5000); }
for (const t of ['pointermove', 'pointerdown', 'keydown', 'focusin']) addEventListener(t, stir, { passive: true });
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
  $('say').blur();
  try { history.replaceState(null, '', '#' + encode(text)); } catch { /* 部分内嵌环境不允许 */ }
  for (let i = queue.length; i--;) if (queue[i].tag === 'text') queue.splice(i, 1);
  for (const b of live) if (b.hold > 2) b.end = Math.min(b.end, now); // 清掉上一句
  write(text);
};
$('mode').onclick = () => setDrawing(!drawing);
$('clear').onclick = () => { strokes = []; drawInk(); };
$('mute').onclick = e => { muted = !muted; e.target.setAttribute('aria-pressed', muted); e.target.textContent = muted ? '打开声音' : '静音'; if (out) out.gain.value = muted ? 0 : .8; if (!muted) wake(); };
let showing = false;
function stopShow() { for (let i = queue.length; i--;) if (queue[i].tag === 'show') queue.splice(i, 1); showing = false; $('show').textContent = '连放一轮'; }
$('show').onclick = () => {
  wake(); if (showing) return stopShow();
  // 方位以当前视线为中心，x 取 -1 到 1
  const wide = Math.min(.62, Math.atan(tx) * .78), c = goal.yaw;
  const at = (t, x, k, y = rand(95, 175)) => later(t, () => { const a = c + x * wide; shell([Math.sin(a) * D, y, Math.cos(a) * D], k); }, 'show');
  for (let i = 0; i < 12; i++) at(i * .85, rand(-1, 1));
  for (let i = 0; i < 5; i++) at(11 + i * .22, -.9 + i * .45, '棕榈', 100);
  for (let i = 0; i < 5; i++) at(14 + i * .22, .9 - i * .45, '光环', 140);
  for (let i = 0; i < 10; i++) at(17 + i * .24, rand(-1, 1), i % 3 ? '菊花' : '牡丹');
  for (let i = 0; i < 4; i++) at(20.6, -.9 + i * .6, '垂柳', 175);
  later(24, stopShow, 'show'); showing = true; $('show').textContent = '停下';
};
if (window.self === window.top) {
  $('share').hidden = false;
  $('share').onclick = async () => {
    const text = $('say').value.trim(), url = location.href.split('#')[0] + (text ? '#' + encode(text) : '');
    try { await navigator.clipboard.writeText(url); toast('链接已复制，对方打开就会看到这句话'); } catch { toast(url, 8000); }
  };
}

/* ---------- 主循环 ---------- */
function sparks(pano) {
  gl.blendFunc(gl.ONE, gl.ONE);
  for (const [prog, k] of [[trails, 1], [heads, 0]]) {
    const { p, u } = prog; gl.useProgram(p);
    gl.uniform3fv(u.uR, view.r); gl.uniform3fv(u.uU, view.u); gl.uniform3fv(u.uF, view.f); gl.uniform2f(u.uTan, tx, ty);
    gl.uniform2f(u.uView, ...(pano ? [FW, FH] : [canvas.width, canvas.height])); gl.uniform1f(u.uPano, pano); gl.uniform1f(u.uTime, now);
    // 星的亮斑随视角缩放，手机上略小
    gl.uniform1f(u.uPx, pano ? .55 : dpr * clamp(H / ty / 1270, .75, 1.7));
    for (const b of live) {
      gl.bindVertexArray(b.vaos[k]); gl.uniform3fv(u.uOrigin, b.o); gl.uniform1f(u.uAge, now - b.born); gl.uniform1f(u.uDrag, b.drag); gl.uniform1f(u.uGrav, b.grav);
      gl.uniform1f(u.uHold, b.hold); gl.uniform1f(u.uTrail, b.trail); gl.uniform1f(u.uSpark, calm ? 0 : b.spark); gl.uniform1f(u.uEmber, b.ember);
      if (k) gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, SEG * 2, b.n); else gl.drawArrays(gl.POINTS, 0, b.n);
    }
  }
}
function layer({ p, u }, a, l) {
  gl.useProgram(p); gl.bindVertexArray(emptyVao);
  [[a, 'uTex'], [l, 'uLit'], [fxTex, 'uFx'], [tex.wet, 'uWet']].forEach(([t, n], i) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, t); if (u[n]) gl.uniform1i(u[n], i); });
  gl.activeTexture(gl.TEXTURE0);
  gl.uniform3fv(u.uR, view.r); gl.uniform3fv(u.uU, view.u); gl.uniform3fv(u.uF, view.f); gl.uniform2f(u.uTan, tx, ty); gl.uniform2f(u.uView, canvas.width, canvas.height);
  gl.uniform1f(u.uTime, calm ? 1 : now); gl.uniform1f(u.uPxAng, 2 * ty / canvas.height); gl.uniform1f(u.uShow, fade);
  const pos = new Float32Array(12), col = new Float32Array(18), pf = new Float32Array(40).fill(1);
  flashes.forEach((f, i) => { const t = now - f.born, q = (Math.exp(-t * 5) * .55 + Math.exp(-t * 1.15) * .45) * .85 * f.power; pos.set([f.x, f.y], i * 2); col.set(f.c.map(v => (v * .8 + .2) * q), i * 3); });
  for (let i = 0; i < 10; i++) { const s = smokes[i], t = s ? now - s.born : 0; pf.set(s ? [s.x + t * .006, s.y - t * .002, s.r * (1 + t * .07), s.d * Math.min(1, t / 1.2) * Math.exp(-t / 14)] : [9, 9, 1, 0], i * 4); }
  gl.uniform2fv(u.uFlashPos, pos); gl.uniform3fv(u.uFlashCol, col); if (u.uPuff) gl.uniform4fv(u.uPuff, pf);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
}
let last = 0, fade = 0, slow = 0, count = 0;
function frame(ms) {
  const raw = (ms - last) / 1000 || 0, dt = Math.min(.05, raw); last = ms; now += dt; fade = Math.min(1, fade + dt / 1.4);
  if (raw < .5 && now > 1.5) { slow += raw; if (++count === 40) { if (slow / 40 > .03 && dpr > 1) { quality *= .8; resize(); } slow = count = 0; } } // 带不动就降一点分辨率
  const e = 1 - Math.exp(-dt * 7); look.yaw += (goal.yaw - look.yaw) * e; look.pitch += (goal.pitch - look.pitch) * e;
  const s = calm || drawing ? 0 : .0016; // 人站着也会轻轻晃
  view = basis(look.yaw + s * (Math.sin(now * .61) + .5 * Math.sin(now * 1.37)), look.pitch + s * (Math.sin(now * .83 + 1) + .4 * Math.sin(now * 1.9)));
  for (let i = 0; i < queue.length;) if (queue[i].at <= now) queue.splice(i, 1)[0].fn(); else i++;
  for (let i = live.length; i--;) if (live[i].end <= now) { live[i].vaos.forEach(v => gl.deleteVertexArray(v)); gl.deleteBuffer(live[i].buf); live.splice(i, 1); }
  gl.enable(gl.BLEND);
  gl.bindTexture(gl.TEXTURE_2D, null); gl.bindFramebuffer(gl.FRAMEBUFFER, fbo); gl.viewport(0, 0, FW, FH); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); sparks(1);
  gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.bindTexture(gl.TEXTURE_2D, fxTex); gl.generateMipmap(gl.TEXTURE_2D);
  gl.viewport(0, 0, canvas.width, canvas.height);
  gl.disable(gl.BLEND); layer(far, tex.city, tex.cityLit);
  gl.enable(gl.BLEND); sparks(0);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); layer(near, tex.near, tex.nearLit);
  requestAnimationFrame(frame);
}
canvas.addEventListener('webglcontextlost', () => toast('画面中断了，刷新页面就能继续', 0));
addEventListener('resize', resize);
addEventListener('hashchange', () => { const t = decode(location.hash); if (t) { $('say').value = t; write(t); } });
$('say').value = decode(location.hash) || '新年快乐';
resize(); Object.assign(goal, home); Object.assign(look, home, { pitch: home.pitch - (calm ? 0 : .16) }); view = base;
toast('正在走到江边…', 0);
function begin() {
  $('toast').hidden = true; stir();
  later(1.6, () => write($('say').value, !turned), 'text'); requestAnimationFrame(t => { last = t; frame(t); });
}
}
