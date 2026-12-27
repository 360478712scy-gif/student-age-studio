/* 动态立绘的绘制 ── 在单独的线程里用 WebGL 画，主线程再忙，呼吸和眨眼也不停顿。
   数据由 portrait_motion.py 备好：网格、几个变形方向、每一刻各用多少、绘制顺序、剪贴用的图形和一张贴图。
   每一帧只算出十几个数交给显卡：顶点 = 原位 + Σ 变形方向 × 用量。待机从头播一遍，之后在第二遍里循环；眨眼的间隔是随机的，与原版相同。
   混合方式照原版的材质：普通层盖上去，正片叠底层乘上去；剪贴图形画进另一张图的各个颜色通道，绘制时按通道取用。
   收到的消息：new 建一块画布；show 载入并开始画；set 换表情、大小、透明度、停走；keep 先读进内存；drop 收掉；count 报告画了多少帧，供测试核对。发出的：shown 第一帧画好；fail 这一份读不了；dead 这台电脑画不了。 */
'use strict';
const PAIRS = 12, FRAME = 1000 / 75, ROWS = 192, KEEP = 10, SOFT = -.5, SOFTWARE = /[?&]software\b/.test(self.location.search);   // 没有显卡的测试环境里允许用处理器模拟
const screens = new Map(), files = new Map();
const HEAD = '#version 300 es\nprecision highp float;';
const VERTEX = `${HEAD}layout(location=0)in vec2 p;layout(location=1)in vec2 t;${[...Array(PAIRS).keys()].map(i => `layout(location=${i + 2})in vec4 m${i};`).join('')}uniform vec2 c[${PAIRS}];uniform vec4 view;out vec2 at;void main(){vec2 q=p;${[...Array(PAIRS).keys()].map(i => `q+=m${i}.xy*c[${i}].x+m${i}.zw*c[${i}].y;`).join('')}gl_Position=vec4((q-view.xy)*view.zw-1.,0.,1.);at=t;}`;
/* how：不透明度、是否正片叠底、是否取蒙版之外。正片叠底落在人物以外的地方，按亮度折成透明度，盖在背景上同样变暗 */
const DRAW = clip => `${HEAD}in vec2 at;uniform sampler2D page;${clip ? 'uniform sampler2D cut;uniform vec4 channel;uniform vec2 size;' : ''}uniform vec3 how;out vec4 o;void main(){vec4 s=texture(page,at,${SOFT.toFixed(2)})*how.x;${clip ? 'float k=dot(texture(cut,gl_FragCoord.xy/size),channel);s*=mix(k,1.-k,how.z);' : ''}o=how.y>.5?vec4(s.rgb+1.-s.a,dot(vec3(s.a)-s.rgb,vec3(1./3.))):s;}`;
const CUT = `${HEAD}in vec2 at;uniform sampler2D page;uniform vec4 channel;out vec4 o;void main(){o=channel*texture(page,at).a;}`;
const CHANNEL = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]];

/* ── 读取 ── 数据放在一张 1 × 1 的 PNG 的附加块里。压缩过的原文留着，人物再次登场时不必重新读取 */
function parse(buffer) {
  const v = new DataView(buffer); let at = 8; if (v.getUint32(0) !== 0x89504e47) throw Error('format');
  for (; ;) { if (at + 12 > buffer.byteLength) throw Error('format'); const size = v.getUint32(at); if (v.getUint32(at + 4) === 0x6c76506b) { at += 8; break; } at += 12 + size; }
  const long = v.getUint32(at, true), head = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, at + 4, long))); return { head, buffer, from: at + 4 + long };
}
async function file(url) {
  let hit = files.get(url); if (hit) { files.delete(url); files.set(url, hit); return hit; }
  hit = fetch(url, { cache: 'no-cache' }).then(r => r.ok ? r.arrayBuffer() : Promise.reject(Error(String(r.status)))).then(parse); files.set(url, hit); hit.catch(() => { if (files.get(url) === hit) files.delete(url); });
  while (files.size > KEEP) files.delete(files.keys().next().value); return hit;
}
const unpack = ({ head, buffer, from }, name) => { const [at, size] = head.parts[name]; return new Response(new Blob([new Uint8Array(buffer, from + at, size)]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer(); };
const pause = () => new Promise(done => setTimeout(done, 0));

/* ── 一块画布 ── */
class Screen {
  constructor(id, canvas) {
    this.id = id; this.canvas = canvas; this.turn = 0; this.figure = null; this.cuts = []; this.dirty = true; this.frames = 0; Object.assign(this, { on: true, still: false, face: 0, fade: 1 });
    const gl = this.gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, failIfMajorPerformanceCaveat: !SOFTWARE }); if (!gl) throw Error('webgl');
    canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); this.fail('lost'); });
    const program = (fragment) => { const p = gl.createProgram(); for (const [type, text] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, fragment]]) { const s = gl.createShader(type); gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(p, s); gl.deleteShader(s); } gl.linkProgram(p); return { p }; };
    const list = [this.plain = program(DRAW(false)), this.clipped = program(DRAW(true)), this.cutter = program(CUT)];
    for (const it of list) { if (!gl.getProgramParameter(it.p, gl.LINK_STATUS)) throw Error('webgl'); gl.useProgram(it.p); for (const name of ['c', 'view', 'page', 'cut', 'channel', 'size', 'how']) it[name] = gl.getUniformLocation(it.p, name); gl.uniform1i(it.page, 0); if (it.cut) gl.uniform1i(it.cut, 1); }
    gl.enable(gl.BLEND); gl.disable(gl.DEPTH_TEST); gl.disable(gl.CULL_FACE);
  }
  fail(why) { this.turn++; this.free(); postMessage({ t: 'fail', id: this.id, why }); }
  free(figure = this.figure) { if (!figure) return; const { gl } = this; gl.deleteTexture(figure.page); gl.deleteVertexArray(figure.shape); for (const b of figure.buffers) gl.deleteBuffer(b); if (figure === this.figure) this.figure = null; }

  async show(m) {
    const turn = ++this.turn; this.set(m); this.start = { time: m.time || 0, from: m.from }; this.fresh = m.seq; this.fades = null;
    if (this.figure?.url === m.url) { this.rest(); this.dirty = true; wake(); return; }
    try {
      const pack = await file(m.url); if (turn !== this.turn) return; const { head } = pack; if (head.version !== 1 || head.shapes > PAIRS * 2) throw Error('version');
      const [corners, motion, triangles, sway, lids, page] = await Promise.all(['corners', 'motion', 'triangles', 'sway', 'lids', 'page'].map(name => unpack(pack, name))); if (turn !== this.turn) return;
      const figure = await this.upload(head, { corners, motion, triangles, page }, () => turn === this.turn); if (turn !== this.turn) { this.free(figure); return; }
      this.free(); Object.assign(figure, { url: m.url, head, sway: new Float32Array(sway), lids: new Float32Array(lids) }); this.figure = figure; this.rest(); this.dirty = true; wake();
    } catch (error) { if (turn === this.turn) this.fail(String(error?.message || error)); }
  }
  /* 贴图分段送给显卡，每段之间让别的人物先画，画面不停顿 */
  async upload(head, data, here) {
    const { gl } = this, [wide, high] = head.page, figure = { buffers: [], page: gl.createTexture(), shape: gl.createVertexArray() }, buffer = (kind, bytes) => { const b = gl.createBuffer(); figure.buffers.push(b); gl.bindBuffer(kind, b); gl.bufferData(kind, bytes, gl.STATIC_DRAW); };
    gl.bindVertexArray(figure.shape); buffer(gl.ARRAY_BUFFER, data.corners); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 12, 0); gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 2, gl.UNSIGNED_SHORT, true, 12, 8);
    buffer(gl.ARRAY_BUFFER, data.motion); for (let i = 0; i < head.shapes / 2; i++) { gl.enableVertexAttribArray(i + 2); gl.vertexAttribPointer(i + 2, 4, gl.SHORT, true, head.shapes * 4, i * 8); }
    buffer(gl.ELEMENT_ARRAY_BUFFER, data.triangles); gl.bindVertexArray(null);
    const levels = 1 + Math.floor(Math.log2(Math.max(wide, high))), pixels = new Uint8Array(data.page), bind = () => { gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, figure.page); }; bind(); gl.texStorage2D(gl.TEXTURE_2D, levels, gl.RGBA8, wide, high);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    for (let y = 0; y < high; y += ROWS) { const n = Math.min(ROWS, high - y); bind(); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, y, wide, n, gl.RGBA, gl.UNSIGNED_BYTE, pixels, y * wide * 4); gl.flush(); await pause(); if (!here()) return figure; }
    bind(); gl.generateMipmap(gl.TEXTURE_2D); return figure;
  }
  set(m) {
    if (m.fades !== undefined) { this.fades = m.fades; this.dirty = true; }
    for (const k of ['face', 'on', 'still', 'fade']) if (m[k] !== undefined && m[k] !== this[k]) { this[k] = m[k]; this.dirty = true; }
    if (m.w && (this.canvas.width !== m.w || this.canvas.height !== m.h)) { this.canvas.width = m.w; this.canvas.height = m.h; this.cuts.forEach(c => { this.gl.deleteTexture(c.picture); this.gl.deleteFramebuffer(c.frame); }); this.cuts = []; this.dirty = true; if (this.figure && this.fresh === undefined) this.draw(0); }   // 改大小会清空画布，同一刻就重画，不露出空白
    wake();
  }
  /* 登场时从头开始；换服装时接着原来的往下走 */
  rest() { const b = this.figure.head.blinks, old = screens.get(this.start.from); this.time = old?.figure ? old.time : this.start.time; this.blinks = old?.blinks?.map(v => ({ ...v })) || []; this.next = old?.figure ? old.next : b ? b.mean + b.spread * (Math.random() * 2 - 1) : Infinity; }
  get moving() { return !!this.figure && this.on && !this.still; }
  /* 登场与退场的淡入淡出。原版逐层改变不透明度，不是把整个人当作一张图 */
  get shade() { const f = this.fades; if (!f) return this.fade; const t = (performance.timeOrigin + performance.now() - f.at) / 1000, list = f.list, i = list.findIndex(v => v[0] > t); if (i < 0) { this.fades = null; return this.fade = list.at(-1)[1]; } if (!i) return list[0][1]; const [a, x] = list[i - 1], [b, y] = list[i]; return x + (y - x) * (t - a) / (b - a); }

  /* 剪贴用的图。原版每组图形只有 128 点见方，这里取画面的一半大小 */
  cut(bank) {
    if (this.cuts[bank]) return this.cuts[bank]; const { gl } = this, w = Math.max(1, this.canvas.width >> 1), h = Math.max(1, this.canvas.height >> 1), picture = gl.createTexture(), frame = gl.createFramebuffer(); gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, picture); gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA8, w, h);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v); gl.bindFramebuffer(gl.FRAMEBUFFER, frame); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, picture, 0); return this.cuts[bank] = { picture, frame, w, h };
  }
  amounts(seconds) {
    const { head, sway, lids } = this.figure, T = head.loop, out = this.out ??= new Float32Array(PAIRS * 2); out.fill(0);
    if (this.moving) { this.time += seconds; this.next -= seconds; for (const b of this.blinks) b.age += seconds; if (this.next < 0) { const { mean, spread } = head.blinks; this.blinks.push({ age: 0 }); this.next = head.blinkLength + mean + spread * (Math.random() * 2 - 1); } if (this.blinks[0]?.age * head.blinkRate >= head.blinkRows - 1) this.blinks.shift(); if (this.time > 2 * T) this.time = T + (this.time - T) % T; }
    const n = head.idle, row = this.time * head.rate, i = Math.min(Math.floor(row), head.rows - 1), f = row - i, get = (r, k) => sway[Math.max(0, Math.min(head.rows - 1, r)) * n + k];
    for (let k = 0; k < n; k++) { const a = get(i - 1, k), b = get(i, k), c = get(i + 1, k), d = get(i + 2, k); out[k] = b + .5 * f * (c - a + f * (2 * a - 5 * b + 4 * c - d + f * (3 * (b - c) + d - a))); }
    for (const { age } of this.blinks) { const at = Math.max(0, Math.min(head.blinkRows - 1.001, age * head.blinkRate)), r = Math.floor(at), g = at - r; for (let k = 0; k < head.lids; k++) out[n + k] += lids[r * head.lids + k] * (1 - g) + lids[(r + 1) * head.lids + k] * g; }
    return out;
  }
  draw(seconds) {
    const { gl, figure, canvas } = this, { head } = figure, shade = this.shade, picture = head.pictures[head.faces[this.face] ?? head.faces[0]], amounts = this.amounts(seconds), [x, y, w, h] = head.view; this.dirty = false; this.frames++;
    gl.bindVertexArray(figure.shape); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, figure.page); let now = null; const use = it => { if (now === it) return; now = it; gl.useProgram(it.p); gl.uniform2fv(it.c, amounts); gl.uniform4f(it.view, x, y, 2 / w, 2 / h); if (it.size) gl.uniform2f(it.size, canvas.width, canvas.height); };
    const banks = new Set(picture.masks.map(([channel]) => channel >> 2)); if (banks.size) { gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_COLOR); gl.clearColor(0, 0, 0, 0); }
    for (const bank of banks) { const c = this.cut(bank); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, figure.page); gl.bindFramebuffer(gl.FRAMEBUFFER, c.frame); gl.viewport(0, 0, c.w, c.h); gl.clear(gl.COLOR_BUFFER_BIT); use(this.cutter); for (const [channel, runs] of picture.masks) if (channel >> 2 === bank) { gl.uniform4fv(this.cutter.channel, CHANNEL[channel & 3]); for (const [first, count] of runs) gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_SHORT, first * 2); } }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, canvas.width, canvas.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); let mode = -1, bound = -1;
    const shut = this.blinks.at(-1), step = shut ? shut.age * head.blinkRate : 1e9, veil = head.veils.map(v => { if (step >= v.length - 1) return v[0]; const i = Math.floor(step); return v[i] + (v[i + 1] - v[i]) * (step - i); });
    for (const [first, count, blend, channel, outside, opacity, fading] of picture.draws) {
      if (blend !== mode) { mode = blend; blend === 1 ? gl.blendFuncSeparate(gl.ZERO, gl.SRC_COLOR, gl.ONE, gl.ONE_MINUS_SRC_ALPHA) : blend ? gl.blendFuncSeparate(gl.ONE, gl.ONE, gl.ZERO, gl.ONE) : gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); } const it = channel < 0 ? this.plain : this.clipped; use(it);
      if (channel >= 0) { if (channel >> 2 !== bound) { bound = channel >> 2; gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, this.cuts[bound].picture); } gl.uniform4fv(it.channel, CHANNEL[channel & 3]); } gl.uniform3f(it.how, (fading < 0 ? opacity : veil[fading]) * shade, blend === 1 ? 1 : 0, outside); gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_SHORT, first * 2);
    }
    gl.bindVertexArray(null); if (this.fresh !== undefined) { const seq = this.fresh; this.fresh = undefined; postMessage({ t: 'shown', id: this.id, seq }); }
  }
  drop() { this.turn++; this.free(); screens.delete(this.id); this.gl.getExtension('WEBGL_lose_context')?.loseContext(); }
}

/* ── 逐帧 ── 没有人物需要画时完全停下。高刷新率的屏幕上也只画每秒 60 帧，与原版相同 */
let last = 0, asked = false;
const ask = self.requestAnimationFrame ? f => self.requestAnimationFrame(f) : f => setTimeout(() => f(performance.now()), 16);
function wake() { if (!asked) { asked = true; ask(tick); } }
function tick(now) {
  asked = false; let busy = false; const due = now - last >= FRAME, seconds = Math.min(.1, Math.max(0, now - last) / 1000);
  for (const s of screens.values()) if (s.figure && (s.moving || s.dirty || s.fades)) { busy ||= s.moving || !!s.fades || !due; if (due) s.draw(last ? seconds : 0); }
  if (due) last = now; if (busy) wake(); else last = 0;
}
onmessage = ({ data: m }) => {
  if (m.t === 'new') { try { screens.set(m.id, new Screen(m.id, m.canvas)); } catch { postMessage({ t: 'dead' }); } return; }
  if (m.t === 'keep') { file(m.url).catch(() => {}); return; } if (m.t === 'count') { postMessage({ t: 'count', list: [...screens.values()].map(s => ({ id: s.id, frames: s.frames, time: s.time, moving: s.moving })) }); return; }
  const s = screens.get(m.id); if (!s) return; if (m.t === 'show') s.show(m); else if (m.t === 'set') s.set(m); else if (m.t === 'drop') s.drop();
};
