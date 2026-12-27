/* 后台画面：窗的碎裂与拼合、保存时迸出的光片、总览里的全息像。移植自「浮城」的画面线程。
   全部画在后台线程的画布上，页面忙的时候也不掉帧；没有东西可画时立刻停笔，不占处理器和显卡。
   没有显卡加速的电脑不画，由 desk-fx.js 换成直接显示。浏览器不支持后台画布时，同一份代码在页面里跑。 */
(() => {
'use strict';
const core = (post, next) => {
  const rnd = (a, b) => a + Math.random() * (b - a), clock = () => performance.now(), cnv = (w, h) => typeof OffscreenCanvas === 'function' ? new OffscreenCanvas(w, h) : Object.assign(document.createElement('canvas'), { width: w, height: h });

  // 虚拟机、远程桌面会拿处理器冒充显卡，failIf… 拦不住：再看一眼名字，是软件画布就当没有
  const hard = gl => { if (!gl) return null; const e = gl.getExtension('WEBGL_debug_renderer_info'); return /swiftshader|llvmpipe|softpipe|basic render|software/i.test(String(gl.getParameter(e ? e.UNMASKED_RENDERER_WEBGL : gl.RENDERER))) ? null : gl; };

  // ── 碎片 ── 几拨可以同时在画，画完就把画布缩成一个点，不占显存
  function Shards(c) {
    let g = null, list = [], raf = 0, width = 0, height = 0, k = 1, last = 0, turn = 0, late = 0;
    // 有些软件里的浏览器内核，后台线程画着画着就不再给下一帧了，碎片会停在半空。等不到就自己接着走；连着三次等不到，告诉前台换个地方画
    const step = () => { const me = ++turn, go = by => { if (me !== turn) return; if (by) { if (++late === 3) post({ t: 'stuck' }); } else late = 0; loop(); }; next(() => go(false)); setTimeout(() => go(true), 240); return 1; };
    const loop = () => { raf = 0; g.setTransform(k, 0, 0, k, 0, 0); g.clearRect(0, 0, width, height); const now = clock(); list = list.filter(f => f(now)); if (list.length) raf = step(); else { turn++; c.width = c.height = 1; post({ t: 'shards-end', n: last }); } };
    function add(m, draw) { last = m.n; g ??= c.getContext('2d'); if (!list.length || width !== m.w || height !== m.h) { width = m.w; height = m.h; k = m.k; c.width = Math.round(width * k); c.height = Math.round(height * k); } list.push(draw); if (!raf) loop(); post({ t: 'lit', n: m.n }); }
    // 碎裂：把窗口的位置切成一片片三角，从关闭按钮那一角裂开，散成光
    function shatter(m) {
      const { rects, from, hoop, light, gain = 1 } = m;
      const bits = [], chip = tri => {
        const cx = (tri[0][0] + tri[1][0] + tri[2][0]) / 3, cy = (tri[0][1] + tri[1][1] + tri[2][1]) / 3, dx = cx - from.x, dy = cy - from.y, far = Math.hypot(dx, dy) || 1;
        bits.push({ cx, cy, p: tri.map(([a, b]) => [a - cx, b - cy]), wait: far / 5200, vx: dx / far * rnd(40, 150) + rnd(-50, 50), vy: dy / far * rnd(20, 90) - rnd(20, 110), w: rnd(-3.4, 3.4), life: rnd(.3, .6), glow: Math.random() ** 2, warm: Math.random() < .05 });
      };
      for (const r of rects) {
        // 圆钮：从中间裂成一圈，碎的时候还是圆的
        if (r.round) { const n = 9, R = r.width / 2, x = r.left + R, y = r.top + R, a0 = rnd(0, 6.3), o = [x + rnd(-6, 6), y + rnd(-6, 6)], rim = i => { const a = a0 + i / n * 6.2832 + (i % n ? .18 * Math.sin(i * 7.3) : 0); return [x + Math.cos(a) * R, y + Math.sin(a) * R]; }; for (let i = 0; i < n; i++) chip([o, rim(i), rim((i + 1) % n)]); continue; }
        const nx = Math.max(2, Math.round(r.width / 68)), ny = Math.max(2, Math.round(r.height / 68));
        const at = [];
        for (let y = 0; y <= ny; y++) for (let x = 0; x <= nx; x++)
          at.push([r.left + r.width * x / nx + (x && x < nx ? rnd(-21, 21) : 0), r.top + r.height * y / ny + (y && y < ny ? rnd(-21, 21) : 0)]);
        const P = (x, y) => at[y * (nx + 1) + x];
        for (let y = 0; y < ny; y++) for (let x = 0; x < nx; x++) {
          const q = [P(x, y), P(x + 1, y), P(x + 1, y + 1), P(x, y + 1)], flip = Math.random() < .5;
          for (const tri of flip ? [[q[0], q[1], q[2]], [q[0], q[2], q[3]]] : [[q[0], q[1], q[3]], [q[1], q[2], q[3]]]) chip(tri);
        }
      }
      const start = clock();
      add(m, now => {
        const t = (now - start) / 1000;
        let live = 0;
        for (const b of bits) {
          const age = t - b.wait, k = Math.max(0, age) / b.life;
          if (k >= 1) continue;
          live++;
          const s = 1 - k * .55, a = b.w * Math.max(0, age), cos = Math.cos(a) * s, sin = Math.sin(a) * s;
          const x = b.cx + b.vx * Math.max(0, age), y = b.cy + b.vy * Math.max(0, age), fade = (1 - k) * (1 - k);
          g.beginPath();
          b.p.forEach(([px, py], i) => g[i ? 'lineTo' : 'moveTo'](x + px * cos - py * sin, y + px * sin + py * cos));
          g.closePath();
          g.fillStyle = 'rgba(' + (b.warm ? hoop : light ? '255,255,255' : '170,222,234') + ',' + fade * gain * (b.warm ? .4 : light ? .35 + b.glow * .6 : .05 + b.glow * .5) + ')';
          g.fill();
          g.strokeStyle = 'rgba(' + (light ? '110,130,140' : '226,246,250') + ',' + fade * .6 * (.4 + .6 * gain) + ')';
          g.lineWidth = .8; g.stroke();
        }
        return live > 0 && t < 1.6;
      });
    }
    // 从一个框的四边迸出去
    function burst(m) {
      const { r, hoop } = m; const w = r.right - r.left, h = r.bottom - r.top, bits = Array.from({ length: Math.min(64, 26 + Math.round((w + h) / 26)) }, () => { const p = Math.random() * 2 * (w + h), x = p < w ? p : p < w + h ? w : p < 2 * w + h ? p - w - h : 0, y = p < w ? 0 : p < w + h ? p - w : p < 2 * w + h ? h : p - 2 * w - h, dx = x - w / 2, dy = y - h / 2, l = Math.hypot(dx, dy) || 1; return { x: r.left + x, y: r.top + y, vx: dx / l * rnd(40, 190) + rnd(-26, 26), vy: dy / l * rnd(40, 190) - rnd(10, 70), a: rnd(0, 6.3), w: rnd(-7, 7), s: rnd(3, 9), life: rnd(.45, .95), hot: Math.random() < .6 }; }), t0 = clock();
      add(m, now => { const t = (now - t0) / 1000; let live = 0; for (const b of bits) { const k = t / b.life; if (k >= 1) continue; live++; const x = b.x + b.vx * t, y = b.y + b.vy * t + 130 * t * t, a = b.a + b.w * t, s = b.s * (1 - k * .5); g.beginPath(); for (let i = 0; i < 3; i++) g[i ? 'lineTo' : 'moveTo'](x + Math.cos(a + i * 2.09) * s, y + Math.sin(a + i * 2.09) * s); g.closePath(); g.fillStyle = 'rgba(' + (b.hot ? hoop : '255,246,226') + ',' + (1 - k) ** 1.6 + ')'; g.fill(); } return live > 0; });
    }
    return { shatter, burst };
  }

  // ── 成形 ── 晶片从四面八方飞过来，一片咬住一片，拼成窗
  function Form(c) {
    const AIR = 4000, SET = 5000;   // 光圈每秒走多少像素；晶片比光圈晚一步开始落位
    const VERT = `#version 300 es
  precision highp float; layout(location=0) in vec4 P; layout(location=1) in vec4 Q; uniform vec2 view, from; uniform float t, soft, lag; out vec3 bar; out vec4 look; out float far_;
  float h(float n){ return fract(sin(n*127.1+3.7)*43758.5453); }
  vec3 spin(vec3 v, vec3 a, float r){ float c = cos(r), s = sin(r); return v*c+cross(a,v)*s+a*dot(a,v)*(1.-c); }
  void main(){
    vec2 pos = P.xy, mid = P.zw; float r1 = Q.y, r2 = Q.z, r3 = h(r1*7.3+r2), r4 = h(r2*5.1+r1*3.), r5 = h(r1+r2*11.), kind = Q.w; vec2 d = mid-from; float dist = length(d); vec2 dir = d/max(dist,1.);
    float turn, sc = 1., z = 0., fill, edge, flash = 0.; vec2 off = vec2(0.); vec3 ax = normalize(vec3(r1-.5,r3-.5,.0)+1e-3);
    if (kind < .5) {
      float age = t-dist/${AIR.toFixed(1)}, env = smoothstep(-.035,.012,age)*exp(-max(age,0.)/.085); ax = vec3(-dir.y,dir.x,0.); turn = env*(1.5+r3)*(r2>.5?1.:-1.); z = env*(40.+70.*r4); fill = env*(.03+.62*r1*r1*r1)*step(.34,r2); edge = env*(.18+.42*r4); flash = env*env;
    } else {
      float a = dist/${SET.toFixed(1)}+.035+.07*r3, fly = .23+.12*r4, age = t-lag-a, p = clamp(age/fly,0.,1.), k = pow(1.-p,3.4), land = age-fly, seen = smoothstep(0.,.055,age);
      float near = step(.46,r5); z = k*mix(-260.-260.*r4,170.+820.*r5*r5*r5,near); off = (dir*(70.+250.*r1)+vec2(-dir.y,dir.x)*(r2-.5)*260.)*k; turn = k*(2.2+3.6*r4)*(r2>.5?1.:-1.); sc = mix(1.,.45,k*(1.-near*.5));
      float hot = exp(-land*land/.0011), cool = land > 0. ? exp(-land/.105) : 1., cool2 = land > 0. ? exp(-land/.17) : 1.;
      fill = seen*(mix(.10,.07,p)+.52*r1*r1)*cool+hot*(.10+.34*r3); edge = seen*mix(.34,.72,p)*cool2+hot*.55; flash = seen*(1.-p)*.7+hot;
    }
    vec3 v = spin(vec3((pos-mid)*sc*(1.+soft*1.1),0.),ax,turn), n = spin(vec3(0.,0.,1.),ax,turn); vec3 w = vec3(mid+off,z)+v; float s = 1150./max(120.,1150.-w.z); vec2 q = (w.xy-view*.5)*s+view*.5;
    float glint = pow(abs(dot(n,normalize(vec3(-.42,-.60,.68)))),14.); bar = vec3(Q.x<.5,abs(Q.x-1.)<.5,Q.x>1.5); look = vec4(fill*(1.+glint*1.3*flash), edge, glint*flash, step(.945,r2)); far_ = smoothstep(120.,620.,w.z);
    float wc = 1./s; gl_Position = vec4((q.x/view.x*2.-1.)*wc,(1.-q.y/view.y*2.)*wc,0.,wc); if (fill+edge < .004) gl_Position = vec4(3.,3.,0.,1.);
  }`;
    const FRAG = `#version 300 es
  precision highp float; in vec3 bar; in vec4 look; in float far_; uniform float soft, day, gain; uniform vec3 hoop; out vec4 o;
  void main(){
    vec3 fw = fwidth(bar)*mix(1.05,5.,far_); vec3 e3 = smoothstep(fw*.15,fw*1.25,bar); float e = 1.-min(min(e3.x,e3.y),e3.z), rim = min(min(bar.x,bar.y),bar.z)*3.;
    vec3 ice = mix(vec3(.667,.871,.918),vec3(1.),day), line = mix(vec3(.886,.965,.980),vec3(.43,.51,.55),day), amber = hoop;
    if (soft > .5) { float g = smoothstep(0.,1.,rim); float a = (look.x*.20+look.z*.16)*g*g*(1.-day)*gain; o = vec4(mix(ice,amber,look.w)*a,a*.25); return; }
    float f = clamp(look.x*mix(1.,1.25,day)*(.80+.20*rim),0.,.92)*mix(1.,.55,far_)*gain, l = clamp(look.y*e,0.,1.)*mix(1.,.45,far_)*(.35+.65*gain); vec3 c = mix(ice,amber,look.w*.92); c += look.z*.9*(1.-day)*gain;
    float a = f+l*(1.-f); o = vec4((c*f+mix(line,amber,look.w*.6)*l*(1.-f*.4))*1., a);
  }`;
    // 光本身：点击处的一闪、落下来的光线、窗框上跑着的光、最后扫过玻璃的一道反光
    const QV = `#version 300 es
  precision highp float; layout(location=0) in vec4 P; layout(location=1) in vec4 Q; uniform vec2 view; out vec2 uv; flat out vec4 info; void main(){ uv = P.zw; info = Q; gl_Position = vec4(P.x/view.x*2.-1.,1.-P.y/view.y*2.,0.,1.); }`;
    const QF = `#version 300 es
  precision highp float; in vec2 uv; flat in vec4 info; uniform float t, day, lag; uniform vec3 hoop; uniform vec2 from; out vec4 o;
  void main(){
    float kind = info.x, tt = t-lag; vec3 ice = mix(vec3(.80,.95,1.),vec3(.36,.46,.52),day);
    if (kind < .5) { float r = length(uv), a = exp(-t/.10)*(exp(-r*r/900.)*.95+exp(-r*r/9000.)*.28)+exp(-t/.13)*exp(-uv.y*uv.y/5.)*exp(-abs(uv.x)/(60.+t*1500.))*.95; o = vec4(mix(hoop,vec3(1.),exp(-r*r/420.)*exp(-t/.08))*a,a*.35); return; }
    if (kind < 1.5) { float H = info.y, head = (tt-.015)/.24*H*1.06, y = uv.y, on = step(y,head)*smoothstep(-2.,10.,y), tail_ = exp(-(head-y)/190.), core = exp(-uv.x*uv.x/1.6), aura = exp(-uv.x*uv.x/90.); float left = clamp((tt-.26)/.30,0.,1.), a = on*(core*(.92*tail_+.30)+aura*.30*tail_)*(1.-left)+exp(-(uv.x*uv.x+(y-head)*(y-head))/60.)*step(head,H*1.03)*.95; o = vec4(mix(ice,vec3(1.),core*.6)*a,a*.35); return; }
    vec2 s = info.yz; float start = info.w, at = tt-start; vec2 q = abs(uv-s*.5)-s*.5; float inside = max(q.x,q.y), d = abs(inside), L = 2.*(s.x+s.y), run = uv.y < 1.5 ? uv.x : uv.x > s.x-1.5 ? s.x+uv.y : uv.y > s.y-1.5 ? 2.*s.x+s.y-uv.x : L-uv.y; vec2 near = clamp(uv,vec2(0.),s); vec2 dl = vec2(near.x,s.x-near.x), dt = vec2(near.y,s.y-near.y); float m = min(min(dl.x,dl.y),min(dt.x,dt.y));
    run = m == dt.x ? near.x : m == dl.y ? s.x+near.y : m == dt.y ? s.x+s.y+(s.x-near.x) : 2.*s.x+s.y+(s.y-near.y); float half_ = L*.5, go = clamp(at/.36,0.,1.); go = 1.-pow(1.-go,2.6); float a1 = run/half_, a2 = (L-run)/half_, k = min(a1,a2), lit = 1.-smoothstep(go*half_-26.,go*half_+3.,k*half_), tip = exp(-max(0.,go-k)*half_/110.)*lit, fade = exp(-max(0.,at-.36)/.16);
    float core = exp(-d*d/1.4), aura = exp(-d/7.)*step(0.,at), a = (core*(.95*tip+.42*lit)+aura*(.42*tip+.08*lit))*fade*step(0.,at); float g = at-.40, band = exp(-pow((uv.x+uv.y*.42-(g/.42)*(s.x+s.y*.42+240.)+120.)/54.,2.))*step(0.,g)*step(inside,0.)*.17*(1.-day*.2);
    o = vec4(mix(ice,vec3(1.),core*tip)*a+mix(vec3(.86,.97,1.),vec3(1.),day)*band,a*.35+band*mix(.25,.9,day)); }`;
    let kit = null, dead = false, live = null;
    // 画笔只备一套，用完留着下次接着用。没有显卡加速、要靠处理器硬算的电脑不给画（failIf…）：一秒只有十几帧，不如直接淡入淡出
    function ready() {
      if (kit || dead) return kit; try {
        const gl = hard(c.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: true, powerPreference: 'high-performance', failIfMajorPerformanceCaveat: true })); if (!gl) throw new Error('未找到显卡画布');
        const make = (v, f) => { const s = (kind, x) => { const o = gl.createShader(kind); gl.shaderSource(o, x); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o)); return o; }, p = gl.createProgram(); gl.attachShader(p, s(gl.VERTEX_SHADER, v)); gl.attachShader(p, s(gl.FRAGMENT_SHADER, f)); gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p)); const at = {}; return { p, u: n => at[n] ??= gl.getUniformLocation(p, n) }; };
        const mesh = () => { const vao = gl.createVertexArray(), buf = gl.createBuffer(); gl.bindVertexArray(vao); gl.bindBuffer(gl.ARRAY_BUFFER, buf); for (const i of [0, 1]) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 4, gl.FLOAT, false, 32, i * 16); } return { vao, buf, n: 0 }; };
        kit = { c, gl, tri: make(VERT, FRAG), quad: make(QV, QF), tris: mesh(), quads: mesh() }; gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.clearColor(0, 0, 0, 0); c.addEventListener?.('webglcontextlost', () => { kit = null; dead = true; live?.stop(); post({ t: 'noform', msg: '显卡已重置' }); });
      } catch (err) { dead = true; post({ t: 'noform', msg: String(err?.message || err) }); } return kit;
    }
    // 把一块四边形切成大小不一的三角；q 是四个角，窗口斜着放时四个角并不成矩形
    function facets(out, q, cell, kind, skip) {
      const [a, b, c, d] = q, w = (Math.hypot(b[0] - a[0], b[1] - a[1]) + Math.hypot(c[0] - d[0], c[1] - d[1])) / 2, h = (Math.hypot(d[0] - a[0], d[1] - a[1]) + Math.hypot(c[0] - b[0], c[1] - b[1])) / 2, nx = Math.max(2, Math.round(w / cell)), ny = Math.max(1, Math.round(h / cell)), at = [], J = .62;
      for (let y = 0; y <= ny; y++) for (let x = 0; x <= nx; x++) { const u = (x + (x && x < nx ? (Math.random() - .5) * J : 0)) / nx, v = (y + (y && y < ny ? (Math.random() - .5) * J : 0)) / ny; at.push([0, 1].map(i => (a[i] * (1 - u) + b[i] * u) * (1 - v) + (d[i] * (1 - u) + c[i] * u) * v)); }
      const P = (x, y) => at[y * (nx + 1) + x];
      for (let y = 0; y < ny; y++) for (let x = 0; x < nx; x++) { const s = [P(x, y), P(x + 1, y), P(x + 1, y + 1), P(x, y + 1)]; for (const t of Math.random() < .5 ? [[s[0], s[1], s[2]], [s[0], s[2], s[3]]] : [[s[0], s[1], s[3]], [s[1], s[2], s[3]]]) { const mx = (t[0][0] + t[1][0] + t[2][0]) / 3, my = (t[0][1] + t[1][1] + t[2][1]) / 3; if (skip?.(mx, my)) continue; const r1 = Math.random(), r2 = Math.random(); t.forEach((v, i) => out.push(v[0], v[1], mx, my, i, r1, r2, kind)); } }
    }
    const box = r => [[r.left, r.top], [r.right, r.top], [r.right, r.bottom], [r.left, r.bottom]];
    const quad = (out, l, t, r, b, map, info) => { for (const [x, y] of [[l, t], [r, t], [r, b], [l, t], [r, b], [l, b]]) out.push(x, y, ...map(x, y), ...info); };
    const fine = (w, h, d) => Math.min(2, d || 1, Math.sqrt(4.4e6 / (w * h))), room = (w, h) => { if (c.width !== w || c.height !== h) { c.width = w; c.height = h; } };
    // panes：每扇窗的四个角；thread：圆钮那一列的位置；space：要不要让整个屏幕跟着荡一圈
    // spark：窗还没搭好，先让点击处的那圈光走出去；窗搭好后再来一次（joins 写着接哪一圈），光照旧往外走，晶片从此刻开始飞（lag）
    function play({ n, panes, from, thread, light, hoop, space, cell, pace, spark, joins, gain = 1, at: when, w: W_, h: H_, dpr: d_ }) {
      const k = ready(); if (!k || !panes.length && !spark) return post({ t: 'formed', n }); const on = joins && live?.spark === joins ? live.time() : -1, el = when ? Math.min(.6, (performance.timeOrigin + clock() - when) / 1000) * pace : 0, lag = on < 0 ? 0 : on - el; if (on < 0) live?.stop(); else live.leave(); const { gl, tri, quad: qp } = k, dpr = fine(W_, H_, d_);
      const near = p => Math.hypot(Math.max(p[0][0] - from.x, 0, from.x - p[1][0]), Math.max(p[0][1] - from.y, 0, from.y - p[2][1])), T = [], S = []; const hold = panes.map(p => ({ l: Math.min(p[0][0], p[3][0]) - 6, t: Math.min(p[0][1], p[1][1]) - 6, r: Math.max(p[1][0], p[2][0]) + 6, b: Math.max(p[2][1], p[3][1]) + 6 }));
      if (space) facets(T, box({ left: -40, top: -40, right: W_ + 40, bottom: H_ + 40 }), 92, 0, (x, y) => hold.some(r => x > r.l && x < r.r && y > r.t && y < r.b)); for (const p of panes) facets(T, p, cell, 1);
      quad(S, 0, 0, W_, H_, (x, y) => [x - from.x, y - from.y], [0, 0, 0, 0]); if (thread) quad(S, thread.x - 40, thread.top - 30, thread.x + 40, thread.bottom + 30, (x, y) => [x - thread.x, y - thread.top], [1, thread.bottom - thread.top, 0, 0]);
      for (const p of panes) { const [a, b, d, e] = p, w = (b[0] - a[0] + d[0] - e[0]) / 2, h = (e[1] - a[1] + d[1] - b[1]) / 2, m = 26, at = (u, v) => [0, 1].map(i => (a[i] * (1 - u) + b[i] * u) * (1 - v) + (e[i] * (1 - u) + d[i] * u) * v), n = 8; for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { const U = q => (-m + (w + 2 * m) * q / n), V = q => (-m + (h + 2 * m) * q / n), c4 = [[i, j], [i + 1, j], [i + 1, j + 1], [i, j], [i + 1, j + 1], [i, j + 1]]; for (const [x, y] of c4) S.push(...at(U(x) / w, V(y) / h), U(x), V(y), 2, w, h, near(p) / SET + .05); } }
      gl.bindBuffer(gl.ARRAY_BUFFER, k.tris.buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(T), gl.DYNAMIC_DRAW); k.tris.n = T.length / 8; gl.bindBuffer(gl.ARRAY_BUFFER, k.quads.buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(S), gl.DYNAMIC_DRAW); k.quads.n = S.length / 8;
      room(Math.round(W_ * dpr), Math.round(H_ * dpr)); const long = Math.max(0, lag) + Math.max(...(panes.length ? panes : [box({ left: 0, top: 0, right: W_, bottom: H_ })]).flat().map(q => Math.hypot(q[0] - from.x, q[1] - from.y))) / SET + (spark ? .5 : 1.05); let raf = 0, last = 0, t = on < 0 ? Math.max(0, el) : on, over = false;
      const paint = () => { gl.viewport(0, 0, c.width, c.height); gl.clear(gl.COLOR_BUFFER_BIT); const all = p => { gl.useProgram(p.p); gl.uniform2f(p.u('view'), W_, H_); gl.uniform2f(p.u('from'), from.x, from.y); gl.uniform1f(p.u('t'), t); gl.uniform1f(p.u('lag'), lag); gl.uniform1f(p.u('day'), light ? 1 : 0); gl.uniform1f(p.u('gain'), gain); gl.uniform3f(p.u('hoop'), ...hoop.map(v => v / 255)); }; all(tri); gl.bindVertexArray(k.tris.vao); if (!light) { gl.uniform1f(tri.u('soft'), 1); gl.drawArrays(gl.TRIANGLES, 0, k.tris.n); } gl.uniform1f(tri.u('soft'), 0); gl.drawArrays(gl.TRIANGLES, 0, k.tris.n); all(qp); gl.bindVertexArray(k.quads.vao); gl.drawArrays(gl.TRIANGLES, 0, k.quads.n); };
      const stop = () => { if (over) return; over = true; live = null; c.width = c.height = 1; post({ t: 'formed', n }); }; live = { spark: spark ? n : 0, stop, time: () => t, leave() { over = true; live = null; } };
      const tick = () => { if (over || !kit) return; if (on < 0 && when && performance.timeOrigin + clock() < when - 8) return next(tick); const now = clock(); t += last ? Math.min(.034, (now - last) / 1000) * pace : 0; last = now; paint(); if (t < long) next(tick); else stop(); }; next(tick);
    }
    // 趁闲着先把着色程序编好、空画一笔，点下去就不用等
    function stand({ w, h, dpr }) { warm(); if (!kit || live) return; const d = fine(w, h, dpr); room(Math.round(w * d), Math.round(h * d)); kit.gl.viewport(0, 0, c.width, c.height); kit.gl.clear(kit.gl.COLOR_BUFFER_BIT); }
    function warm() { const k = !live && ready(); if (!k) return; const { gl } = k; c.width = c.height = 2; gl.viewport(0, 0, 2, 2); for (const [p, m] of [[k.tri, k.tris], [k.quad, k.quads]]) { gl.useProgram(p.p); gl.bindVertexArray(m.vao); gl.bindBuffer(gl.ARRAY_BUFFER, m.buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(24), gl.DYNAMIC_DRAW); gl.drawArrays(gl.TRIANGLES, 0, 3); } gl.flush(); c.width = c.height = 1; }
    return { play, warm, stand, stop() { live?.stop(); } };
  }

  // ── 全息像 ── 把封面当成一束光投出来，做法见 panel-holo.js 开头
  const pics = new Map();
  const Holo = (() => {
    const HEAD = `#version 300 es
precision highp float; uniform sampler2D pic, map; uniform vec2 turn, lev, size; uniform vec4 crop, lens; uniform float t, show, asp, fa, wave, hit, seed, gap, k, pale; uniform vec3 aura;
const vec3 HOT = vec3(1.,.66,.24), COOL = vec3(.10,.56,.74);
float h(vec2 p){ p = fract(p*vec2(123.34,456.21)); p += dot(p,p+45.32); return fract(p.x*p.y); }
float tone_(vec2 uv, float lod){ return smoothstep(lev.x,lev.y,dot(textureLod(pic,crop.xy+uv*crop.zw,lod).rgb,vec3(.3,.59,.11))); }
float deep(vec2 uv){ return (texture(map,uv).g-.5)*.36+.045*exp(-pow((uv.y-wave)*9.,2.)); }
vec4 toView(vec3 p, float tilt){ float cy = cos(turn.x), sy = sin(turn.x), cx = cos(turn.y+tilt), sx = sin(turn.y+tilt); p = vec3(p.x*cy+p.z*sy, p.y, -p.x*sy+p.z*cy); p = vec3(p.x, p.y*cx-p.z*sx, p.y*sx+p.z*cx); float w = 2.2-p.z; return vec4(p.x/asp*4.1/w, (p.y+.048)*4.1/w, 0., 1.); }
float slip(float y){ float s = floor(y*17.+seed*31.); return step(.62,h(vec2(s,seed+1.3)))*(h(vec2(s,seed+7.1))-.5)*hit; }`;
    // 像：一张跟着明暗起伏的曲面，画三遍，暗部在后、亮部在前
    const FILM_V = HEAD + `
uniform vec2 grid; uniform float layer; out vec2 uv; void main(){ int q = gl_VertexID/6, i = gl_VertexID%6; vec2 c = vec2(q%int(grid.x), q/int(grid.x)), o = vec2(i==1||i==2||i==4?1.:0., i==2||i==4||i==5?1.:0.); uv = (c+o)/grid; vec3 p = vec3((uv.x-.5)*fa*1.02, (.5-uv.y)*.97-.012, deep(uv)+layer*gap); p.x += slip(uv.y)*.16; gl_Position = toView(p,0.); }`;
    const FILM_F = HEAD + `
in vec2 uv; uniform float layer, rows, cols, fine, sure, lift; out vec4 o;
vec3 paint_(vec2 u, float lod){ vec3 c = textureLod(pic,crop.xy+u*crop.zw,lod).rgb; c = clamp((c-lev.x)/(lev.y-lev.x),0.,1.2); float l = dot(c,vec3(.3,.59,.11)); c = max(mix(vec3(l),c,1.22),0.); c = pow(c,vec3(lift)); c = c*(1.+c*.08)/(1.+c*.32); return c+aura*.085*(1.-smoothstep(0.,.55,l)); }
void main(){
    float y = uv.y*rows, id = floor(y), f = abs(fract(y)*2.-1.), aa = fwidth(y)*1.5, ry = (id+.5)/rows, cut = slip(ry), band = exp(-pow((uv.y-wave)*13.,2.)), own = texture(map,uv).r, who = mix(mix(1.,own,.38),own,sure); vec2 u = vec2(uv.x,mix(uv.y,ry,.75));
    float sp = .0022+.05*abs(cut)+.008*band; vec3 c = vec3(paint_(u+vec2(sp,0.),fine).r,paint_(u,fine).g,paint_(u-vec2(sp,0.),fine).b), far = paint_(u,fine+2.6); float l = dot(c,vec3(.3,.59,.11));
    vec2 e = min(uv,1.-uv)*vec2(fa,1.); e.y = min(e.y,(1.-uv.y)*mix(.95,.62,sure)); float edge = min(e.x,e.y), cell = floor(uv.x*cols), r1 = h(vec2(cell,id)), r2 = h(vec2(id,3.7)), keep = smoothstep(.0,mix(.165,.19,sure)*(1.+.12*pale),edge-mix(.055,.016,pale)*r2+.014*sin(t*.6+id*1.9)*r2+.05*(who-.4)); float solid = step(r1,pow(keep,.8)*1.25-.07);
    float cx = fract(uv.x*cols), ax = fwidth(uv.x*cols), slit = smoothstep(0.,ax*1.4,cx-.10)*smoothstep(0.,ax*1.4,.96-cx), dash = mix(slit,1.,smoothstep(.25,.75,keep*(.55+.6*who)));
    float th = mix(.30,.76,pow(clamp(l,0.,1.),.85)), a = smoothstep(th+aa,th-aa,f)*dash; float d = abs(dot(paint_(u+vec2(.007,0.),fine)-paint_(u-vec2(.007,0.),fine),vec3(.33)))+abs(dot(paint_(u+vec2(0.,.007),fine)-paint_(u-vec2(0.,.007),fine),vec3(.33))), line = smoothstep(.14,.55,d);
    float rise = show*1.35-(1.-uv.y), up = smoothstep(0.,.06,rise-r1*.10), lip = up*smoothstep(.20,0.,rise-r1*.10), body = mix(.52,1.,smoothstep(.12,.55,who)); vec3 col;
    if (layer < .5) { col = c*(a+(1.-a)*mix(mix(.42,.22,sure),.60,smoothstep(.42,.90,who)))*body*.92+far*.05; col += HOT*band*(.07+.17*l)*a; col = mix(col,HOT*1.5*a,lip); }
    else { float hi = smoothstep(.52,.82,l); col = (c*.10*hi+mix(c,HOT,.40)*line*.40)*a*who+far*smoothstep(.50,.85,dot(far,vec3(.33)))*.07*who; }
    vec2 pu = crop.xy+u*crop.zw, pin = step(vec2(0.),pu)*step(pu,vec2(1.)); float cutout = smoothstep(.12,.70,textureLod(pic,pu,fine).a)*pin.x*pin.y;
    float foot = smoothstep(.86,.985,uv.y); col = mix(col,HOT*(.25+.75*l)*a,foot*.55); float amp = solid*up*(.22+.78*keep)*cutout*(.94+.06*h(vec2(id,floor(t*9.)))); col *= amp;
    if (layer < .5) { vec2 q = abs(gl_FragCoord.xy/k-lens.xy); float in_ = step(max(q.x,q.y),lens.z)*lens.w; vec4 im = texture(pic,crop.xy+uv*crop.zw); in_ *= im.a*pin.x*pin.y; col = mix(col,im.rgb*(.95+.05*sin(gl_FragCoord.y/k*2.1))*1.08*im.a,in_); float rim = (1.-smoothstep(.12,.86,keep))*(1.-in_), cover = amp*(.62+.30*a)*body; if (pale > .5) { float mist = 1.-.62*rim*rim; cover *= mist; col = mix(col*mist,vec3(cover)*vec3(.97,.985,1.),rim*(.62+.38*rim)); } else col = mix(col,(aura*.34+c*.5)*amp,rim*.42); o = vec4(col,max(in_,cover)); }
    else o = vec4(col*(pale > .5 ? .6 : 1.),0.); }`;
    // 从像上剥落、往上飘的光屑
    const DUST_V = HEAD + `
out vec4 c; void main(){ float i = float(gl_VertexID); vec2 r = vec2(h(vec2(i,1.7)),h(vec2(i,9.2))), s = vec2(h(vec2(i,4.4)),h(vec2(i,6.1))); float life = fract(s.y+t*(.045+.07*s.x)), rim = step(.42,s.x); vec2 uv = rim>.5?(r.x<.5?vec2(r.y*r.y*.16+(r.x<.25?0.:1.)*(1.-r.y*r.y*.32),s.y):vec2(r.y,(r.x<.75?.02:.10)+s.x*.10)):r; float l = tone_(uv,2.); vec3 p = vec3((uv.x-.5)*fa*1.02,(.5-uv.y)*.97-.012,deep(uv)); vec2 away = normalize(vec2(uv.x-.5,.62-uv.y)+1e-3); p.xy += away*life*.12+vec2(sin(t*.8+i)*.006,life*.10); p.z += (s.y-.5)*.16+life*.06+hit*.10*(r.y-.3); p.x += slip(uv.y)*.2;
    gl_Position = toView(p,0.); gl_PointSize = k*(.8+1.9*s.y*s.y); float a = smoothstep(0.,.12,life)*pow(1.-life,1.4)*smoothstep(.5,1.,show)*(.25+.75*l); c = vec4(mix(aura*1.15+.08,HOT*1.2,step(.72,s.x)),a); }`;
    const DUST_F = `#version 300 es
precision highp float; in vec4 c; out vec4 o; void main(){ vec2 q = abs(gl_PointCoord-.5); float a = smoothstep(.5,.34,max(q.x,q.y))*c.a; o = vec4(c.rgb*a,a*.6); }`;
    // 投影盘：四圈光，各转各的
    const DISC_V = HEAD + `
uniform float lay; out vec3 g; void main(){ int ring = gl_VertexID/576, q = (gl_VertexID%576)/6, i = gl_VertexID%6; float s = float(q)+(i==1||i==2||i==4?1.:0.), v = i==2||i==4||i==5?1.:0., an = s/96.*6.28318; float R = ring==0?.330:ring==1?.300:ring==2?.250:.12+.24*fract(t*.22), w = ring==0?.0042:ring==1?.012:ring==2?.0072:.0036; w *= mix(1.,.95/lay,sin(an)*sin(an)); float rr = (R+(v-.5)*w*2.)*min(1.,asp/.64); g = vec3(an/6.28318,v,float(ring)); gl_Position = toView(vec3(cos(an)*rr*.96,-.466,sin(an)*rr*.96*lay),.10*lay); }`;
    const DISC_F = HEAD + `
in vec3 g; out vec4 o; void main(){ float r = g.z, a = r<.5?.75:r<1.5?step(fract(g.x*72.+t*.10),.26)*(.35+.65*step(fract(g.x*8.+t*.10/9.),.12)):r<2.5?step(fract(g.x*3.-t*.055),.62)*.95:(1.-fract(t*.22))*.55; a *= smoothstep(0.,.25,show)*(1.+hit*.8)*smoothstep(0.,1.,min(g.y,1.-g.y)/max(fwidth(g.y)*1.2,1e-4)); vec3 c = mix(HOT,aura*1.2+.1,step(.5,r)*step(r,1.5)); if (pale > .5) { c = mix(vec3(.86,.50,.06),aura*.55+vec3(.18,.10,.02),step(.5,r)*step(r,1.5)); o = vec4(c*a,a); return; } o = vec4(c*a,a*.6); }`;
    // 盘上升起的光：每一道的颜色，就是它上面那一截画的颜色。像的背后还有一圈它自己的光
    const BEAM_V = HEAD + `
uniform float halo; out vec2 g; void main(){ int i = gl_VertexID; vec2 v = vec2(i==1||i==2||i==4?1.:0., i==2||i==4||i==5?1.:0.); g = vec2(v.x*2.-1.,v.y); gl_Position = halo>.5 ? vec4(v*2.-1.,0.,1.) : vec4((v.x*2.-1.)*mix(min(.78,.60/asp),.98*fa/asp,v.y)-sin(turn.x)*.10*v.y, -.80+v.y*.86, 0., 1.); }`;
    const BEAM_F = HEAD + `
uniform float halo; in vec2 g; out vec4 o; void main(){
    if (halo > .5) { vec2 u = vec2(g.x*.5+.5,1.-g.y); vec3 c = textureLod(pic,crop.xy+clamp((u-.5)*.86+.5,0.,1.)*crop.zw,6.2).rgb; vec2 d = (u-vec2(.5,.45))*vec2(1.5*asp/fa,1.18); vec2 m = min(u,1.-u); float a = exp(-dot(d,d)*3.6)*smoothstep(.15,.9,show)*smoothstep(0.,.20,min(m.x*1.2,m.y)); c = mix(c,aura,.35)*a*.30; o = vec4(c,a*.10); return; }
    vec2 n = gl_FragCoord.xy/(size*k)*2.-1.; float gy = (n.y+.80)/.86, gx = (n.x+sin(turn.x)*.10*gy)/mix(min(.78,.60/asp),.98*fa/asp,gy);
    float x = gx*.5+.5, col = floor(x*58.), r = h(vec2(col,2.3)), thin = smoothstep(.5,.12,abs(fract(x*58.)-.5)), dip = sqrt(max(0.,1.-gx*gx))*.13, run = fract(t*(.10+.16*r)+r*7.), pulse = exp(-pow((gy-run*1.1)*9.,2.)); vec3 c = textureLod(pic,crop.xy+vec2(x*.84+.08,.86)*crop.zw,3.4).rgb;
    float a = step(0.,gy)*step(gy,1.)*step(abs(gx),1.)*smoothstep(-.02,.10,gy-.13+dip)*pow(max(0.,1.-gy),1.5)*(1.-pow(min(1.,abs(gx)),5.))*(.10+.34*thin*step(.42,r)+pulse*thin*.55*step(.55,r))*smoothstep(0.,.35,show)*(1.+hit*.8); c = mix(c*1.5+.05,HOT,.30*(1.-gy)); o = vec4(c*a,a*.25); }`;
    // 边上的刻度和扫描窗
    const MARK_V = `#version 300 es
void main(){ vec2 p = vec2(gl_VertexID==1?3.:-1., gl_VertexID==2?3.:-1.); gl_Position = vec4(p,0.,1.); }`;
    const MARK_F = HEAD + `
out vec4 o; float bar(float d, float w){ return smoothstep(w+.6,w-.2,abs(d)); }
void main(){ vec2 p = gl_FragCoord.xy/k; p.y = size.y-p.y; float a = 0.; vec2 e = min(p,size-p)-5.; float L = 13.; a = max(a,(bar(e.x-.7,.75)*step(e.y,L)*step(-.2,e.y)+bar(e.y-.7,.75)*step(e.x,L)*step(-.2,e.x))*.85);
    float x = size.x-p.x, top = 34., bot = size.y-44., in_ = step(top,p.y)*step(p.y,bot), n = (p.y-top)/7., big = step(mod(floor(n+.5),5.),.5); a = max(a,in_*bar((fract(n+.5)-.5)*7.,.42)*step(6.,x)*step(x,big>.5?13.:9.5)*(big>.5?.62:.34)); float wy = clamp(mix(top,bot,wave),top-8.,bot+8.), d = abs(p.y-wy); a = max(a,step(top,wy)*step(wy,bot)*smoothstep(.6,-.4,d-(x-15.)*.75)*step(15.,x)*step(x,21.));
    vec3 c = mix(aura*1.1+.12,HOT*1.1,.55); a *= smoothstep(.2,.8,show);
    if (lens.w>.01) { vec2 q = abs(vec2(p.x,size.y-p.y)-lens.xy); float m = max(q.x,q.y), z = lens.z, fr = bar(m-z,.55), co = bar(m-z-3.5,1.)*step(z*.55,min(q.x,q.y)), cr = bar(m-z-5.,5.)*step(min(q.x,q.y),.55); float b = max(max(fr*.55,co),cr*.8)*lens.w; o = vec4(mix(c*a,HOT*1.15*b,step(a,b)),max(a,b)*.8); return; }
    if (pale > .5) { o = vec4(vec3(.84,.50,.08)*a,a); return; } o = vec4(c*a,a*.7); }`;
    // 没有封面时浮着的那枚晶石
    function gem() { const c = cnv(300, 400), g = c.getContext('2d'); g.translate(150, 200); const P = [[0, -150], [92, 0], [0, 150], [-92, 0], [22, 14]], F = [[0, 1, 4, '#ffffff'], [0, 4, 3, '#b9d6da'], [4, 1, 2, '#7fa3a8'], [3, 4, 2, '#41585c']]; for (const [a, b, d, k] of F) { g.beginPath(); g.moveTo(...P[a]); g.lineTo(...P[b]); g.lineTo(...P[d]); g.closePath(); g.fillStyle = k; g.fill(); } return c; }
    // 看一眼封面：主色拿去染整个菜单，明暗范围拿来定扫描线的粗细
    function read(img) {
      try { const c = cnv(24, 32), g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0, 24, 32); const d = g.getImageData(0, 0, 24, 32).data, L = []; let x0 = 24, y0 = 32, x1 = -1, y1 = -1, holes = 0; for (let y = 0; y < 32; y++) for (let x = 0; x < 24; x++) if (d[(y * 24 + x) * 4 + 3] > 40) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); } else holes++; const rect = holes > 30 && x1 > x0 && y1 > y0 ? [Math.max(0, x0 - .5) / 24, Math.max(0, y0 - .5) / 32, (Math.min(24, x1 + 1.5) - Math.max(0, x0 - .5)) / 24, (Math.min(32, y1 + 1.5) - Math.max(0, y0 - .5)) / 32] : [0, 0, 1, 1]; let r = 0, gg = 0, b = 0, n = 0; for (let i = 0; i < d.length; i += 4) { if (d[i + 3] < 40) continue; const hi = Math.max(d[i], d[i + 1], d[i + 2]), lo = Math.min(d[i], d[i + 1], d[i + 2]), w = (hi - lo) / 255 * (hi / 255) + .02; r += d[i] * w; gg += d[i + 1] * w; b += d[i + 2] * w; n += w; L.push((d[i] * .3 + d[i + 1] * .59 + d[i + 2] * .11) / 255); } L.sort((x, y) => x - y); const lo = L[Math.floor(L.length * .03)], hi = L[Math.floor(L.length * .985)], mid = L.reduce((a, v) => a + Math.max(0, Math.min(1, (v - lo) / Math.max(.2, hi - lo))), 0) / L.length; return { rect, cut: holes > 30, color: [r, gg, b].map(v => Math.round(v / n)), lift: mid < .36 ? .94 - Math.min(.26, (.36 - mid) * 1.7) : .94, lev: [Math.min(.12, lo * .8), Math.max(.26, Math.min(1, hi * 1.06))] }; } catch { return { rect: [0, 0, 1, 1], color: null, lift: .94, lev: [0, .9] }; }
    }
    // 从边上往里走，越要跨过颜色变化才到得了的地方，越像主体；再偏向中间和下面。人、物、风景都给得出一层像样的前后
    function relief(img, crop) {
      const w = 40, h = 54, out = new Uint8Array(w * h * 4); let d; try { const c = cnv(w, h), g = c.getContext('2d', { willReadFrequently: true }), iw = img.width, ih = img.height; g.drawImage(img, crop[0] * iw, crop[1] * ih, crop[2] * iw, crop[3] * ih, 0, 0, w, h); d = g.getImageData(0, 0, w, h).data; } catch { d = null; }
      const at = (x, y) => y * w + x, cost = new Float32Array(w * h).fill(1e9), gap = (a, b) => { a *= 4; b *= 4; return Math.max(0, Math.hypot(d[a] - d[b], d[a + 1] - d[b + 1], d[a + 2] - d[b + 2]) / 255 - .045); }; let s = new Float32Array(w * h);
      if (d) { for (let x = 0; x < w; x++) { cost[at(x, 0)] = 0; cost[at(x, h - 1)] = .5; } for (let y = 0; y < h; y++) { const k = y > h * .7 ? .3 : 0; cost[at(0, y)] = Math.min(cost[at(0, y)], k); cost[at(w - 1, y)] = Math.min(cost[at(w - 1, y)], k); }
        for (let n = 0; n < 6; n++) { for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = at(x, y); if (x) cost[i] = Math.min(cost[i], cost[i - 1] + gap(i, i - 1)); if (y) cost[i] = Math.min(cost[i], cost[i - w] + gap(i, i - w)); } for (let y = h - 1; y >= 0; y--) for (let x = w - 1; x >= 0; x--) { const i = at(x, y); if (x < w - 1) cost[i] = Math.min(cost[i], cost[i + 1] + gap(i, i + 1)); if (y < h - 1) cost[i] = Math.min(cost[i], cost[i + w] + gap(i, i + w)); } }
        const top = [...cost].sort((a, b) => a - b)[Math.floor(w * h * .92)] || 1; for (let i = 0; i < s.length; i++) s[i] = Math.min(1, cost[i] / Math.max(.12, top)); }
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const u = x / (w - 1) - .5, v = y / (h - 1) - .46; s[at(x, y)] = s[at(x, y)] * .58 + Math.exp(-(u * u) / .085 - (v * v) / .15) * .52; }
      const soft = (q, n) => { for (; n; n--) { const o = new Float32Array(q.length); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { let a = 0, c = 0; for (let j = -1; j < 2; j++) for (let i = -1; i < 2; i++) { const X = x + i, Y = y + j; if (X < 0 || Y < 0 || X >= w || Y >= h) continue; a += q[at(X, Y)]; c++; } o[at(x, y)] = a / c; } q = o; } return q; }, near = soft(s, 1), deep = soft(s, 4);
      let inn = 0, all = 0; if (d) for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) { const i = at(x, y), g = gap(i, i + 1) + gap(i, i + w); all += g; inn += g * Math.max(0, Math.min(1, (near[i] - .30) / .35)); } const r = all ? 1 - inn / all : 0, sure = d ? 1 - Math.max(0, Math.min(1, (r - .30) / .16)) : 1;
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = at(x, y); out[i * 4] = Math.min(255, near[i] * 255); out[i * 4 + 1] = Math.max(0, Math.min(255, (deep[i] * .74 + y / h * .26) * 255)); out[i * 4 + 3] = 255; } return { w, h, out, sure: sure * sure * (3 - 2 * sure) };
    }
    // 取封面的哪一块：平常的图裁到合适的宽高；抠好的图整个留着，不够的那边往外补空，脚落在盘上
    function frame(k, ia, fa, cw, ch) { const R = k.rect; if (!k.cut) return [R[0] + (1 - cw) / 2 * R[2], R[1] + (1 - ch) * .16 * R[3], cw * R[2], ch * R[3]]; const w = ia > fa ? R[2] : R[2] * fa / ia, h = ia > fa ? R[3] * ia / fa : R[3]; return [R[0] - (w - R[2]) / 2, R[1] - (h - R[3]), w, h]; }
    // 灰扑扑的封面也要投得出颜色：提亮、提纯，太灰就用冷青色
    function vivid(c) { if (!c) return [.36, .82, .92]; const m = Math.max(...c, 1), v = c.map(x => x / m), lo = Math.min(...v), sat = 1 - lo; if (sat < .07) return [.42, .84, .94]; const k = Math.max(1, .62 / sat); return v.map(x => Math.max(.10, 1 - (1 - x) * k)); }
    return (id, c, m) => {
      const gl = hard(c.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: false, failIfMajorPerformanceCaveat: true })), lay = m.lay; let w = m.w, h = m.h, pale = m.pale, calm = m.calm, idle = false;
      let P = null, tex = null, map = null, mapAt = '', img = null, look = null, raf = 0, last = 0, t = 0, show = 0, to = 0, mx = 0, my = 0, sx = 0, sy = 0, src = null, gone = false, hit = 0, seed = 0, next_ = 5, wave = -.4, gap = .055, wide = .055, over = 0, see = 0, lx = 0, ly = 0, gx = 0, gy = 0, cut = 1, sure = 1, late = 0, tries = 0, took = 1e3, beat = 0, rise = 0, until = 0; const one = new Uint8Array(4);
      const fail = why => { P = null; post({ t: 'plain', id, msg: String(why?.message || why || '') }); };
      if (gl) try {
        const make = (v, f) => { const s = (kind, x) => { const o = gl.createShader(kind); gl.shaderSource(o, x); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o)); return o; }, p = gl.createProgram(); gl.attachShader(p, s(gl.VERTEX_SHADER, v)); gl.attachShader(p, s(gl.FRAGMENT_SHADER, f)); gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p)); const at = {}; return { p, u: n => at[n] ??= gl.getUniformLocation(p, n) }; };
        P = { beam: make(BEAM_V, BEAM_F), disc: make(DISC_V, DISC_F), film: make(FILM_V, FILM_F), dust: make(DUST_V, DUST_F), mark: make(MARK_V, MARK_F) }; gl.bindVertexArray(gl.createVertexArray()); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      } catch (err) { P = null; fail(err); } else fail('未找到显卡画布');
      const ease = (from, goal, dt, speed) => from + (goal - from) * (1 - Math.exp(-dt * speed));
      function paint(dt) {
        const k = 2 * cut; if (!w || !h || !img) return; const pw = Math.round(w * k), ph = Math.round(h * k); if (c.width !== pw || c.height !== ph) { c.width = pw; c.height = ph; } gl.viewport(0, 0, pw, ph);
        const still = calm; t += dt; if (rise && performance.timeOrigin + clock() >= rise) rise = 0; show = rise ? 0 : ease(show, to, dt, 1.9); sx = ease(sx, mx, dt, 4); sy = ease(sy, my, dt, 4); hit = still ? 0 : Math.max(0, hit - dt * 2.6); wide = ease(wide, gap, dt, 3); see = ease(see, over, dt, 9); lx = ease(lx, gx, dt, 14); ly = ease(ly, gy, dt, 14);
        if (!still) { wave += dt * .30; if (wave > 1.9) wave = -.25; if (t > next_) { next_ = t + 4.5 + Math.random() * 5; hit = Math.max(hit, .55); } if (hit > .02 && Math.random() < dt * 16) seed = Math.random() * 9; } else wave = -1;
        const asp = w / h, iw = img.width, ih = img.height, R = look.rect, ia = iw * R[2] / (ih * R[3]), fa = Math.min(asp, Math.max(ia, .70)); let cw = 1, ch = 1; if (ia > fa) cw = fa / ia; else ch = ia / fa;
        const box = frame(look, ia, fa, cw, ch), tag = src + box.map(v => v.toFixed(2)); if (mapAt !== tag) { mapAt = tag; const m = relief(img, box); sure = m.sure; map ??= gl.createTexture(); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, map); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, m.w, m.h, 0, gl.RGBA, gl.UNSIGNED_BYTE, m.out); for (const [a, b] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, a, b); gl.activeTexture(gl.TEXTURE0); }
        gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); const yaw = still ? .16 : sx * .34 + Math.sin(t * .42) * .17, pitch = still ? 0 : sy * .16 + Math.sin(t * .31) * .035;
        const use = p => { gl.useProgram(p.p); gl.uniform2f(p.u('turn'), yaw, pitch); gl.uniform4f(p.u('crop'), ...box); gl.uniform1i(p.u('map'), 1); gl.uniform2f(p.u('lev'), ...look.lev); gl.uniform3f(p.u('aura'), ...look.glow); gl.uniform2f(p.u('size'), w, h); gl.uniform4f(p.u('lens'), lx, h - ly, 40, see); for (const [n, v] of [['t', t], ['show', show], ['asp', asp], ['fa', fa], ['wave', wave], ['hit', hit], ['seed', seed], ['gap', wide], ['k', k], ['pale', pale ? 1 : 0]]) gl.uniform1f(p.u(n), v); return p; };
        const lit = use(P.beam); for (const v of [1, 0]) { gl.uniform1f(lit.u('halo'), v); gl.drawArrays(gl.TRIANGLES, 0, 6); } gl.uniform1f(use(P.disc).u('lay'), lay); gl.drawArrays(gl.TRIANGLES, 0, 2304);
        const f = use(P.film); gl.uniform2f(f.u('grid'), 40, 56); gl.uniform1f(f.u('sure'), sure); gl.uniform1f(f.u('lift'), look.lift); gl.uniform1f(f.u('rows'), Math.round(h / 3)); gl.uniform1f(f.u('cols'), Math.round(w * fa / asp / 5.2)); gl.uniform1f(f.u('fine'), Math.max(0, Math.log2((ih > 900 ? 900 : ih) * box[3] / (h / 3)) - 1.3)); for (let i = 0; i < 2; i++) { gl.uniform1f(f.u('layer'), i); gl.drawArrays(gl.TRIANGLES, 0, 40 * 56 * 6); }
        use(P.dust); gl.drawArrays(gl.POINTS, 0, 1100); use(P.mark); gl.drawArrays(gl.TRIANGLES, 0, 3);
      }
      function tick() {
        raf = 0; if (gone || idle || !P) return; const ms = clock(), busy = Math.abs(to - show) > .01 || hit > .02 || Math.abs(over - see) > .02 || over > 0; const b = busy ? 0 : Math.floor((performance.timeOrigin + ms + 4) / (1000 / 30)); if (busy ? ms - last < 14 : b === beat) { raf = next(tick); return; } beat = b; const gapMs = ms - last, dt = Math.min(.05, gapMs / 1000 || .016); last = ms; const from = tries < 6 && show > .02 ? clock() : 0; paint(dt);
        if (from) { gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, one); if (++tries > 2) took = Math.min(took, clock() - from); if (tries === 6 && took > 10) cut = Math.max(.4, Math.sqrt(10 / took)); }
        late = Math.max(0, late + (gapMs > 58 && gapMs < 400 ? 1 : -.25)); if (late > 14 && cut > .55) { cut *= .78; late = 0; }
        if (Math.abs(to - show) > .01 || !calm && (over > 0 || see > .02 || hit > .02 || clock() < until)) raf = next(tick);
      }
      const wake = (ms = 5200) => { until = Math.max(until, clock() + ms); if (!raf && !gone && !idle && img && P) { last = clock(); raf = next(tick); } };
      function use(p, own) {
        if (gone) return; img = p; const seen = read(p); look = { rect: seen.rect, cut: seen.cut, lift: seen.lift, lev: seen.lev, glow: vivid(own ? null : seen.color) }; post({ t: 'color', id, c: own ? null : seen.color }); if (!P) return;
        try { if (!tex) tex = gl.createTexture(); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, p); } catch (err) { return fail(err); }
        gl.generateMipmap(gl.TEXTURE_2D); for (const [a, b] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, a, b); mapAt = ''; show = calm ? 1 : 0; to = 1; wake();
      }
      // 封面在这边读、这边解码、这边缩小。几十兆的封面也不会卡住酒馆
      async function small(b) { const big = Math.max(b.width, b.height); if (big <= 900) return b; const k = 900 / big, s = await createImageBitmap(b, { resizeWidth: Math.max(1, Math.round(b.width * k)), resizeHeight: Math.max(1, Math.round(b.height * k)), resizeQuality: 'high' }); b.close?.(); return s; }
      const keep = (url, b) => { pics.set(url, b); if (pics.size > 5) { const [k, old] = pics.entries().next().value; pics.delete(k); if (old !== img) old.close?.(); } };
      async function set(url, given) {
        if (url === src && !given) return; src = url; if (!url) return use(gem(), true); const had = pics.get(url); if (had) { pics.delete(url); pics.set(url, had); return use(had); }
        try { let b = given; b ||= await createImageBitmap(await (await fetch(url)).blob()); b = await small(b); keep(url, b); if (src === url) use(b); }
        catch { if (src !== url) return; if (given === undefined) { src = null; post({ t: 'help', id, url }); } else use(gem(), true); }   // 这边解不开的格式，请页面用图片标签解一次
      }
      c.addEventListener?.('webglcontextlost', () => { if (!gone && P) fail('显卡已重置'); });
      return { set, none(url) { if (src === null || src === url) { src = url; use(gem(), true); } }, replay(at) { if (!calm) { show = 0; to = 1; rise = at || 0; wake(); } }, point(x, y) { mx = x; my = y; }, spread(v) { gap = v; }, tone(v) { pale = v; wake(); }, calm(v) { calm = v; }, pop(v) { if (!calm) { hit = Math.max(hit, v); seed = Math.random() * 9; wave = -.15; wake(); } }, size(a, b) { w = a; h = b; }, rest(on) { idle = on; if (!on) wake(); },
        spot(x, y) { gx = x; gy = y; if (!over) { lx = gx; ly = gy; } over = 1; wake(); }, leave() { over = 0; wake(1600); }, again() { if (!calm) { show = 0; hit = .7; wake(); } }, end() { gone = true; gl?.getExtension('WEBGL_lose_context')?.loseContext(); } };
    };
  })();


  // ── 进场 ── 移植自「浮城」的潜入：一片虚空里悬着几百根彩色光柱，慢慢漂来；编辑器每准备好一样，速度快一截。
  // 全部就绪后猛地加速，四道环门从身边掠过，尽头开出一个圆洞，洞里就是编辑器。界面还没画好时一直追着环门飞，画好了（free）才开
  const Dive = (() => {
    const FULL = `#version 300 es
out vec2 uv; void main(){ vec2 p = vec2(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1.); uv = vec2(p.x*.5+.5,.5-p.y*.5); gl_Position = vec4(p,0.,1.); }`;
    const VOID = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform float t, as, day, veil, open, glow, spin, eye; uniform vec4 gates;
float h2(vec2 p){ p = fract(p*vec2(123.34,456.21)); p += dot(p,p+45.32); return fract(p.x*p.y); }
void main(){
  vec2 p = vec2((uv.x-.5)*as,uv.y-eye); float r = length(p), an = atan(p.x,-p.y)/6.28318+.5;
  vec3 c = day > .5 ? mix(vec3(1.),vec3(.80,.88,.95),smoothstep(.15,1.15,r)) : mix(vec3(.035,.075,.095),vec3(.010,.016,.022),smoothstep(.0,.75,r));
  c += (day > .5 ? vec3(0.) : vec3(1.,.74,.42)*.55*exp(-r*r*mix(90.,9.,glow))*(.25+glow));
  // 洞口：外缘一圈光，往里是另一头的世界
  float hole = smoothstep(open-.004-open*.05,open+.004,r), a = veil*(open > .001 ? hole : 1.); vec3 light = vec3(0.); float la = 0.;
  if (open > .001) { float d = abs(r-open), ring = exp(-d*d*mix(9000.,500.,clamp(open,0.,1.)))+.35*exp(-d*10.); if (day > .5) { float thin = exp(-d*d*mix(60000.,6000.,clamp(open,0.,1.))), soft = .55*exp(-d*9.); light += (vec3(1.,.66,.24)*thin+vec3(1.)*soft)*veil/.8; la = max(la,min(1.,thin+soft)/.8); } else { light += vec3(1.,.80,.50)*ring*veil; la = max(la,min(1.,ring)); } }
  // 掠过的环门：和背景里的环同一种做法，一圈暗金属，内侧一道琥珀色的虚线
  for (int i = 0; i < 4; i++) { float z = gates[i]; if (z <= .02) continue; float R = .62/z, w = .030/z, e = r-R, band = smoothstep(w,w*.86,abs(e)), line = smoothstep(w*.17,w*.05,abs(e+w*.62)), dash = step(.28,fract(an*46.+float(i)*.37+t*.05*spin)); float seen = smoothstep(9.,5.,z); vec3 metal = day > .5 ? mix(vec3(.86,.90,.95),vec3(1.),smoothstep(-w,w,e)) : mix(vec3(.035,.045,.055),vec3(.13,.16,.18),smoothstep(-w,w,e)); c = mix(c,metal,band*seen*a); a = max(a,band*seen*veil); light += vec3(1.,.70,.32)*line*dash*seen*veil*1.3; la = max(la,line*dash*seen); }
  c += (h2(gl_FragCoord.xy+fract(t)*77.)-.5)/255.; o = vec4(c*a+light*(day > .5 ? .8 : 1.),day > .5 ? max(a,la*.8) : a);
}`;
    const RODV = `#version 300 es
precision highp float; uniform float as, t, way, fast, day, veil, open, eye; out vec4 c; out vec2 g; out float seen;
float h(float n){ return fract(sin(n*127.1+311.7)*43758.5453); }
void main(){
  int i = gl_VertexID; float n = float(gl_InstanceID), a = h(n)*6.28318, r = .34+pow(h(n+.31),.62)*6.4, Z = 74., len = mix(1.6,8.5,h(n+.57)*h(n+.57))*(1.+fast*2.6), z = -Z+mod(h(n+.77)*Z+way*(.85+.3*h(n+.11)),Z+len);
  float near = -.12, za = min(z,near), zb = min(z-len,near-.01); vec2 dir = vec2(cos(a),sin(a)), pa = dir*r/-za, pb = dir*r/-zb; float w = mix(.009,.060,h(n+.93)*h(n+.93)*h(n+.23)); bool head = i==1||i==2||i==4; float side = i==2||i==4||i==5?1.:-1.;
  vec2 p = head?pa:pb, q = normalize(pa-pb+1e-6); float wide = w/(head?-za:-zb); p += vec2(-q.y,q.x)*side*max(wide,.0009); g = vec2(head?1.:0.,side); gl_Position = vec4(p.x/as*2.,(p.y+.5-eye)*2.,0.,1.);
  float k = h(n+.45); vec3 col = day > .5 ? (k<.24?vec3(1.,.60,.16):k<.44?vec3(.10,.66,.86):k<.60?vec3(.95,.32,.42):k<.76?vec3(.30,.46,.95):k<.88?vec3(.98,.80,.20):vec3(.55,.80,.40)) : (k<.40?vec3(1.,.64,.22):k<.66?vec3(.22,.80,.90):k<.82?vec3(.92,.94,.96):k<.93?vec3(1.,.36,.30):vec3(.42,.50,1.));
  seen = smoothstep(-Z,-Z*.55,z)*smoothstep(.35,-1.2,za-near)*veil; if (z-len > near) seen = 0.; c = vec4(col,h(n+.67));
}`;
    const RODF = `#version 300 es
precision highp float; in vec4 c; in vec2 g; in float seen; out vec4 o; uniform float day, open, as, glow, eye; uniform vec2 res; void main(){
  float v = abs(g.y), aa = fwidth(g.y)*1.2, body = smoothstep(1.,1.-aa-.02,v), core = smoothstep(.55,.05,v), tail = smoothstep(0.,.55,g.x), tip = smoothstep(1.,.985,g.x); vec2 p = vec2((gl_FragCoord.x/res.x-.5)*as,gl_FragCoord.y/res.y-1.+eye); float out_ = open > .001 ? smoothstep(open*.92,open*1.12,length(p)) : 1.; float a = body*mix(.12,1.,tail)*seen*out_*(.35+.65*c.a);
  if (day > .5) { vec3 k = mix(c.rgb,vec3(1.),core*.55*tail); o = vec4(k*a,a); } else { vec3 k = c.rgb*(.35+.65*body)+vec3(1.)*core*.55*tail; o = vec4(k*a*(.75+.6*glow),0.); } }`;
    const COUNT = 1500, clamp = (v, a, b) => Math.min(b, Math.max(a, v)), ease = (a, b, x) => { x = clamp((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };
    return c => {
      let gl = null, P = null, W = 0, H = 0, day = 0, live = false, lit = false, last = 0, clock_ = 0, way = 0, eye = .46, speed = 1.2, want = 0, got = 0, run = -1, free = false, at = 0, wait = 0, held = false, opened = false;
      const end = () => { if (!live) return; live = false; c.width = c.height = 1; gl.getExtension('WEBGL_lose_context')?.loseContext(); };
      const make = (v, f) => { const s = (kind, x) => { const o = gl.createShader(kind); gl.shaderSource(o, x); gl.compileShader(o); return o; }, p = gl.createProgram(); gl.attachShader(p, s(gl.VERTEX_SHADER, v)); gl.attachShader(p, s(gl.FRAGMENT_SHADER, f)); gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) || '着色程序'); const seat = {}, kind = {}; for (let i = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) - 1; i >= 0; i--) { const u = gl.getActiveUniform(p, i); seat[u.name] = gl.getUniformLocation(p, u.name); kind[u.name] = u.type; } return { p, set(o) { gl.useProgram(p); for (const k in o) if (seat[k]) { const v = o[k]; if (typeof v === 'number') gl.uniform1f(seat[k], v); else if (v.length === 2) gl.uniform2f(seat[k], ...v); else gl.uniform4f(seat[k], ...v); } } }; };
      function start(m) {
        try { gl = hard(c.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, powerPreference: 'high-performance', failIfMajorPerformanceCaveat: true })); if (!gl) throw new Error('未找到显卡画布'); P = { hole: make(FULL, VOID), rod: make(RODV, RODF) }; } catch (err) { return post({ t: 'dive-none', msg: String(err?.message || err) }); }
        c.addEventListener?.('webglcontextlost', () => { if (live) { live = false; post({ t: 'dive-none', msg: '显卡已重置' }); } }); size(m); day = m.day ? 1 : 0; live = true; last = clock(); next(tick);
      }
      function size(m) { const k = Math.min(1.5, m.k || 1, Math.sqrt(4.2e6 / (m.w * m.h))); W = Math.round(m.w * k); H = Math.round(m.h * k); if (c.width !== W || c.height !== H) { c.width = W; c.height = H; } eye = m.eye || eye; }
      function tick() {
        if (!live) return; const now = clock(), dt = Math.min(.05, (now - last) / 1000 || .016); last = now; clock_ += dt; if (paint(dt) === false) return; if (!lit) { lit = true; post({ t: 'dive-lit' }); } next(tick);
      }
      function paint(dt) {
        got += (want - got) * (1 - Math.exp(-dt * 3.2)); let open = 0, glow = got * .55, fast = 0; const gates = [0, 0, 0, 0];
        if (run >= 0) {
          run += dt; const r = run, boost = Math.pow(ease(0, 1.05, r), 2.2); fast = boost; glow = Math.max(glow, ease(0, 1, r)); speed += ((8 + boost * 92) - speed) * (1 - Math.exp(-dt * 6));
          if (at) { wait = Math.max(0, r + (at - performance.timeOrigin - clock()) / 1000 - .72); at = 0; free = true; } if (!free && r - wait > .60) { wait = r - .60; if (wait > .1 && !held) { held = true; post({ t: 'dive-held' }); } } const q = r - wait;
          // 四道环门，一道比一道快。后两道跟着开门的时间走
          [.30, .60, .82, .98].forEach((g, i) => { const d = (g - (i < 2 ? r : q)) * (9 + i * 7); gates[i] = d > 0 && d < 9 ? Math.max(.05, d) : 0; }); open = q > .72 ? Math.pow(ease(.72, 1.42, q), 2.1) * 1.65 : 0;
          if (q > .72 && !opened) { opened = true; post({ t: 'dive-open' }); } if (q > 1.52) { end(); post({ t: 'dive-landed' }); return false; }
        } else speed += ((1.1 + got * 7) - speed) * (1 - Math.exp(-dt * 1.6));
        way += dt * speed; const as = W / H; gl.viewport(0, 0, W, H); gl.disable(gl.BLEND); P.hole.set({ t: clock_, as, day, veil: 1, open, glow, spin: 1 + fast * 20, gates, eye }); gl.drawArrays(gl.TRIANGLES, 0, 3);
        gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, day ? gl.ONE_MINUS_SRC_ALPHA : gl.ONE); P.rod.set({ as, t: clock_, way, fast, day, veil: 1, open, glow, eye, res: [W, H] }); gl.drawArraysInstanced(gl.TRIANGLES, 0, 6, COUNT);
      }
      return { start, size(m) { if (live) size(m); }, tone(v) { day = v ? 1 : 0; }, progress(v) { want = clamp(v, 0, 1); }, go() { if (run < 0) { run = 0; wait = 0; } }, free(t) { free = true; at = t || 0; }, end };
    };
  })();

  let shards = null, form = null, dive = null; const holos = new Map(), H = m => holos.get(m.id);
  const DO = {
    ping() { post({ t: 'pong' }); }, shards(m) { shards = Shards(m.canvas); }, shatter(m) { shards?.shatter(m); }, burst(m) { shards?.burst(m); }, formcanvas(m) { form = Form(m.canvas); }, form(m) { form?.play(m); }, unform() { form?.stop(); }, warm() { form?.warm(); }, stand(m) { form?.stand(m); },
    dive(m) { dive = Dive(m.canvas); dive.start(m); }, 'dive-size'(m) { dive?.size(m); }, 'dive-tone'(m) { dive?.tone(m.v); }, 'dive-at'(m) { dive?.progress(m.v); }, 'dive-go'() { dive?.go(); }, 'dive-free'(m) { dive?.free(m.at); }, 'dive-end'() { dive?.end(); dive = null; },
    holo(m) { holos.set(m.id, Holo(m.id, m.canvas, m)); }, set(m) { H(m)?.set(m.url, m.bmp); }, none(m) { H(m)?.none(m.url); }, replay(m) { H(m)?.replay(m.at); }, point(m) { H(m)?.point(m.x, m.y); }, spread(m) { H(m)?.spread(m.v); }, tone(m) { H(m)?.tone(m.v); }, calm(m) { H(m)?.calm(m.v); }, pop(m) { H(m)?.pop(m.v); }, size(m) { H(m)?.size(m.w, m.h); }, rest(m) { H(m)?.rest(m.v); }, spot(m) { H(m)?.spot(m.x, m.y); }, leave(m) { H(m)?.leave(); }, again(m) { H(m)?.again(); }, hend(m) { H(m)?.end(); holos.delete(m.id); }
  };
  return m => { try { DO[m.t]?.(m); } catch (err) { post({ t: 'oops', msg: String(err?.stack || err) }); } };
};
if (typeof document === 'undefined') { const run = core(m => postMessage(m), f => self.requestAnimationFrame(f)); onmessage = e => run(e.data); }
else window.DeskStageCore = core;
})();
