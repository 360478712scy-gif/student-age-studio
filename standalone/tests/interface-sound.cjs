// 界面音效：录音齐全；同一下点击只响一声；全屏预览、关闭开关、窗口在后台时不出声；程序改动不响
const fs = require('fs'), path = require('path'), vm = require('vm'), assert = require('assert'), at = f => path.join(__dirname, '..', f), read = f => fs.readFileSync(at(f), 'utf8');
const tapes = JSON.parse(read('desk-sound.json')), used = new Set(['page', 'close', 'gather', 'win', 'open']);
for (const f of fs.readdirSync(at('.')).filter(f => f.endsWith('.js'))) { const s = read(f); for (const m of s.matchAll(/(?:DeskSound\??\.play|Sound\.play)\((?:[^'()]*\?)?'([a-z]+\d?)'(?::'([a-z]+)')?/g)) { used.add(m[1]); if (m[2]) used.add(m[2]); } }
for (const m of read('desk-sound.js').matchAll(/\bplay\((?:[^'()]*\? *)?'([a-z]+)'/g)) used.add(m[1]);
for (const n of used) { assert(tapes[n], '缺少录音：' + n); const b = Buffer.from(tapes[n], 'base64'); assert(b.length > 900 && (b.slice(0, 3).toString() === 'ID3' || b[0] === 0xff), '录音损坏：' + n); }
assert(Object.keys(tapes).every(n => /^[a-z]+[1-5]?$/.test(n)), '录音名称须能写进地址');

function world() {
  const heard = [], on = {}, state = {}; let now = 1000, timers = [];
  class Ctx { constructor() { this.state = 'running'; this.currentTime = 0; this.destination = {}; } createGain() { return { gain: { value: 1, setValueAtTime() {}, linearRampToValueAtTime() {} }, connect: x => x }; } createStereoPanner() { return { pan: { value: 0 }, connect: x => x }; }
    createBufferSource() { const s = { playbackRate: { value: 1 }, connect: x => x, start() { heard.push([s.buffer.name, Math.round(s.playbackRate.value * 1000) / 1000]); }, stop() {} }; return s; } decodeAudioData(b) { return Promise.resolve({ name: b.name, sampleRate: 1000, getChannelData: () => [1] }); } resume() { return Promise.resolve(); } suspend() { return Promise.resolve(); } }
  const body = { classes: new Set(), classList: { contains: c => body.classes.has(c) } }, document = { hidden: false, body };
  const w = { document, AudioContext: Ctx, performance: { now: () => now }, navigator: {}, Math, Promise, Map, Set, Number, String, console, setTimeout: (f, ms = 0) => { timers.push([now + ms, f]); return timers.length; }, clearTimeout() {}, fetch: u => Promise.resolve({ ok: true, arrayBuffer: () => Promise.resolve({ name: /sound\/([a-z]+\d?)\.mp3/.exec(u)[1] }) }), addEventListener: (n, f) => (on[n] ||= []).push(f), Desk: { state: { get: (k, v) => k in state ? state[k] : v, set: (k, v) => { state[k] = v; } } } };
  w.window = w; vm.runInNewContext(read('desk-sound.js'), w); const flush = async () => { for (let i = 0; i < 12; i++) await Promise.resolve(); const due = timers.filter(t => t[0] <= now); timers = timers.filter(t => t[0] > now); due.forEach(t => t[1]()); for (let i = 0; i < 12; i++) await Promise.resolve(); };
  return { w, heard, on, state, body, document, flush, pass(ms) { now += ms; }, async ready(...n) { const p = w.DeskSound.arm(n); for (let i = 0; i < 6; i++) { await flush(); now += 700; } await p; heard.length = 0; }, fire: (n, e) => (on[n] || []).forEach(f => f(e)) };
}
const button = (attrs = {}, cls = '') => { const b = { disabled: false, getAttribute: k => attrs[k] ?? null, hasAttribute: k => k in attrs, matches: s => s.split(',').some(x => x.startsWith('[') ? x.slice(1, -1).split('=')[0] in attrs : cls && x === '.' + cls), closest: s => s === '.li' ? cls === 'li' ? b : null : b }; return b; }, press = b => ({ isTrusted: true, target: b });
(async () => {
  const t = world(); await t.ready('pick', 'move', 'window', 'shut', 'page', 'drop', 'on', 'off', 'step', 'bad', 'undo', 'close', 'gather'); const got = () => { const v = t.heard.map(x => x[0]); t.heard.length = 0; t.pass(2000); return v; }, S = t.w.DeskSound;
  t.fire('click', press(button())); t.pass(1); await t.flush(); assert.deepStrictEqual(got(), ['pick'], '普通按钮响一声');
  t.fire('click', press(button({}, 'li'))); t.pass(1); await t.flush(); assert.deepStrictEqual(got(), ['move'], '选中一行');
  t.fire('click', press(button({ role: 'switch', 'aria-checked': 'true' }))); t.pass(1); await t.flush(); assert.deepStrictEqual(got(), ['off'], '拨开关');
  t.fire('click', press(button())); S.play('window'); t.pass(1); await t.flush(); assert.deepStrictEqual(got(), ['window'], '点按钮开窗只响开窗的一声');
  t.fire('click', { isTrusted: false, target: button() }); t.pass(1); await t.flush(); assert.deepStrictEqual(got(), [], '程序触发的点击不响');
  t.fire('click', press(button({ 'data-page': 'story' }))); t.pass(1); await t.flush(); assert.deepStrictEqual(got(), ['page'], '点页签'); t.fire('click', press(button({ 'data-page': 'story', 'aria-current': 'page' }))); t.pass(1); await t.flush(); assert.deepStrictEqual(got(), [], '已在这一页');
  t.body.classes.add('story-fullscreen'); S.play('window'); t.fire('click', press(button())); t.pass(1); await t.flush(); assert.deepStrictEqual(got(), [], '全屏预览只有原版的声音'); t.body.classes.clear();
  t.document.hidden = true; S.play('bad'); assert.deepStrictEqual(got(), [], '窗口在后台'); t.document.hidden = false; t.w.DeskVoice = { now: {} }; S.play('bad'); assert.deepStrictEqual(got(), [], '语音输入收音时'); delete t.w.DeskVoice;
  S.note('保存失败', 'error'); assert.deepStrictEqual(got(), ['bad']); S.note('已撤销：修改对话', 'note'); assert.deepStrictEqual(got(), ['undo']); S.note('已复制。', 'note'); assert.deepStrictEqual(got(), []);
  S.play('step', { v: 0 }); t.pass(100); S.play('step', { v: 1 }); const rates = t.heard.map(x => x[1]); assert(rates[1] / rates[0] > 3.9, '滑杆越往右音越高'); got(); S.play('step', { v: .5 }); S.play('step', { v: .6 }); assert.strictEqual(got().length, 1, '太密的不响');
  t.state.sound = false; S.play('window'); assert.deepStrictEqual(got(), [], '关闭以后'); S.play('dive', { force: true }); assert.deepStrictEqual(got(), [], '没有备好的录音不出声，也不报错');
  console.log('界面音效：录音 ' + used.size + ' 种，触发规则通过');
})().catch(e => { console.error(e); process.exit(1); });
