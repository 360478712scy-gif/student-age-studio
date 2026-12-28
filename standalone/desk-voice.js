/* 语音控制。按住麦克风（或快捷键）说话，松开后发送；点一下进入连续对话，每停顿一次发送一句。
   声音由页面收好交给服务端，服务端边听边回文字：AI 工具自己能听的，整句交给它；不能的用本机识别。见 assistant_voice.py。
   “保存”“撤销”“打开人物”这类短指令直接执行，不经过 AI 工具 */
(() => {
'use strict';
const D = window.Desk, M = window.DeskMap, { toast, fail, ask } = D, TAP = 350;
const call = async (op, body) => { const r = await fetch('/api/assistant/voice?op=' + op, { method: 'POST', headers: { 'X-Studio-Token': window.STUDIO_TOKEN, 'Content-Type': 'application/octet-stream' }, body: body || '' }), v = await r.json().catch(() => ({})); if (!r.ok) throw Error(v.error || '语音识别失败。'); return v; };
let now = null, seen = {};   // now：正在进行的一次；seen：各连接能不能用语音
const emit = () => dispatchEvent(new CustomEvent('desk-voice'));
const link = () => window.DeskAI?.link?.() || null, look = async (fresh = false) => { const id = link() || '', hit = seen[id]; if (hit && !fresh && Date.now() - hit.at < 6e4) return hit; const v = await D.api('assistant/voice-state?' + new URLSearchParams({ link: id })); return seen[id] = { ...v, at: Date.now() }; };

/* ── 短指令 ── */
const plain = t => t.replace(/[\s，。！？、,.!?~～]+/g, '').replace(/^(请|帮我|麻烦|现在)+/, '').replace(/(一下|吧|好吗)$/, '');
const places = () => [...M.sections.flatMap(s => [[s.label, s.pages[0]], ...s.pages.map(p => [M.label(p), p])]), ...Object.entries(M.alias).map(([id, a]) => [a[2], id]), ['剧本', 'story'], ['设置', '@settings'], ['事件管理', 'story'], ['主页', 'home']];
const tap = (name, none) => { const b = document.querySelector(`[data-do=${name}]`); if (!b || b.disabled) return void toast(none); b.click(); };
const QUICK = [
  [/^保存(模组|修改)?$/, () => D.save.dirty() ? D.save.run() : toast('没有未保存的修改。')], [/^(撤销|撤回|退回)(上一步)?$/, () => tap('undo', '没有可撤销的操作。')], [/^(重做|恢复上一步)$/, () => tap('redo', '没有可重做的操作。')],
  [/^(停|停下|停止|别做了|先停|中止)$/, () => window.DeskAI.halt()], [/^(结束|退出|关闭)(语音|对话|聆听|录音)$/, () => end(true)], [/^(播放|试播|预览)(事件|剧情|对话)?$/, () => { const b = document.querySelector('.scene-player-controls button:not([disabled])'); if (!b || !b.offsetParent) return false; b.click(); }],
  [/^(?:打开|切换到|切到|进入|转到|回到|去)(.{1,10}?)(?:页面|界面|页)?$/, m => { const hit = places().find(([l]) => l === m[1]); if (!hit) return false; if (hit[1] === '@settings') return window.STUDIO_OPEN_SETTINGS(); window.STUDIO_NAV.openPage(hit[1]); toast(`已打开“${hit[0]}”。`); }],
];
function quick(text) { const t = plain(text); if (t.length > 14) return false; for (const [re, fn] of QUICK) { const m = re.exec(t); if (m && fn(m) !== false) return true; } return false; }

/* ── 准备 ── 本机缺少识别组件时先征得同意再下载 */
async function prepare() {
  let v = await look(); if (v.local === 'ready' || v.tool) return v; if (v.loading && !v.loading.error) { toast(`正在下载语音识别组件，已完成 ${Math.round(v.loading.part * 100)}%。`); return null; }
  if (v.local !== 'download') { await ask({ title: '语音识别不可用', text: '此电脑没有可用的本机语音识别。连接 Codex 后可使用其语音识别。', yes: '确定' }); return null; }
  if (!await ask({ title: '下载语音识别组件', text: `识别在本机完成。需下载约 ${Math.round(v.size / 1048576)} MB，仅此一次。`, yes: '下载' })) return null; await install(); return null;
}
async function install() { await call('install'); toast('正在下载语音识别组件，可继续编辑。'); const t = setInterval(async () => { const v = await look(true).catch(() => null); if (!v || v.loading && !v.loading.error) { emit(); return; } clearInterval(t); emit(); toast(v.loading?.error ? '下载失败：' + v.loading.error : '语音识别已可使用。', v.loading?.error ? 'note' : undefined); }, 1500); }
const refused = e => e?.name === 'NotAllowedError' ? '麦克风权限未开启，可在系统设置的“隐私”中允许拾光工坊使用麦克风。' : e?.name === 'NotFoundError' ? '未找到麦克风。' : e?.name === 'NotReadableError' ? '麦克风正被其他程序使用。' : /[\u4e00-\u9fff]/.test(e?.message) ? window.STUDIO_TELL(e) : (window.STUDIO_KEEP(e), '无法使用麦克风。');

/* ── 收音 ── Mac 由主程序收音（网页收音在 WKWebView 里会断续），其他系统由网页收音；交来的都是 0.1 秒一段的 16 kHz 单声道 PCM16 */
const mac = window.webkit?.messageHandlers, host = window.STUDIO_NATIVE_CAPABILITIES?.microphone && mac?.studioMicrophone; let serial = 0;
function take(me, pcm) {
  if (me.gone) return; const v = new Int16Array(pcm); let sum = 0; for (const x of v) sum += x * x;
  me.queue.push(new Uint8Array(pcm)); me.level = Math.min(1, Math.max(0, (10 * Math.log10(sum / v.length / 2 ** 30 + 1e-10) + 55) / 45)); document.documentElement.style.setProperty('--hear', me.level.toFixed(2));
}
async function listen(me) {
  if (host) return new Promise((done, bad) => {   // 第一段声音到了才算开始
    const id = me.host = ++serial; me.drop = done;
    window.STUDIO_MICROPHONE = e => { if (e.id !== id) return; if (!e.pcm) { const x = Object.assign(Error('无法使用麦克风。'), { name: { denied: 'NotAllowedError', noDevice: 'NotFoundError' }[e.problem] || 'Error' }); if (me.state === 'open') return bad(x); toast(refused(x), 'note'); return end(); } take(me, Uint8Array.from(atob(e.pcm), c => c.charCodeAt(0)).buffer); done(); };
    host.postMessage({ action: 'start', id });
  });
  if (mac) throw Error('当前客户端不支持语音输入，请更新客户端。');
  me.media = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); if (me.gone) return shut(me);
  me.ctx = new AudioContext({ sampleRate: 16000 }); await me.ctx.audioWorklet.addModule('/voice-worklet.js'); if (me.gone) return shut(me);   // 由浏览器换成 16 kHz
  const node = new AudioWorkletNode(me.ctx, 'pcm16', { numberOfOutputs: 0, channelCount: 1, channelCountMode: 'explicit' }); node.port.onmessage = e => take(me, e.data); me.ctx.createMediaStreamSource(me.media).connect(node); await me.ctx.resume();
}
function shut(me) { me.gone = true; if (me.host) host.postMessage({ action: 'stop', id: me.host }); me.drop?.(); me.media?.getTracks().forEach(t => t.stop()); me.media = null; me.ctx?.close?.().catch(() => {}); me.ctx = null; me.quiet?.(); me.quiet = null; document.documentElement.style.removeProperty('--hear'); }
addEventListener('pagehide', () => { if (now) shut(now); });   // 重新载入页面时主程序也要停止收音
async function pump(me) {
  while (!me.done || me.queue.length) {
    if (!me.queue.length) { await new Promise(r => setTimeout(r, 25)); continue; } const parts = me.queue.splice(0), all = new Uint8Array(parts.reduce((n, p) => n + p.length, 0)); parts.reduce((at, p) => (all.set(p, at), at + p.length), 0);
    const v = await call('audio', all); if (me.cut) return; if (v.text !== undefined && v.text !== me.text) { me.text = v.text; emit(); } if (v.draft && !v.final) { me.wait = v.draft; emit(); } if ('final' in v) { me.wait = ''; heard(v, me); }
  }
}
function heard(v, me) { const text = String(v.final || '').trim(); if (v.problem) toast(v.problem, 'note'); if (!text && !v.clip) return emit(); if (text && quick(text)) return emit(); window.DeskAI.heard(text, { clip: v.clip, free: me.free }); emit(); }

/* 第一次把录音交给某个 AI 工具时说明一次 */
function tell(name) { if (!name) return; const told = D.state.get('voice-told', []); if (told.includes(name)) return; D.state.set('voice-told', [...told, name].slice(-20)); toast(`录音随消息发送给“${name}”。可在“工坊设置 › AI 助手”中改为仅在本机识别。`, 'note'); }
const start = me => call('start', JSON.stringify({ link: link(), model: window.DeskAI?.model?.() || null, names: names(), project: window.STUDIO_CURRENT_PROJECT?.(), handsFree: me.free }));
async function begin(free = false) {
  if (now) return; const me = now = { free, queue: [], text: '', wait: '', level: 0, at: performance.now(), state: 'open' }; emit();
  try {
    const v = await prepare(); if (!v || me.gone) { if (now === me) now = null; return emit(); } await window.DeskAI.show(true, null, true); me.quiet = window.StudentAgeAudioFocus?.hold?.();
    const open = listen(me), sent = me.free, ready = start(me); ready.catch(() => {}); await open; if (me.gone) return; me.state = 'on'; emit(); const got = await ready; me.live = got.live; tell(got.tool); if (me.free !== sent) me.live = (await start(me)).live; await (me.flow = pump(me));
  } catch (e) { const cut = me.gone && !me.done; me.cut = true; shut(me); if (now === me) now = null; call('cancel').catch(() => {}); emit(); if (cut) return; if (host && e?.name === 'NotAllowedError') { if (await ask({ title: '麦克风权限未开启', text: '在系统设置的“隐私与安全性 › 麦克风”中允许拾光工坊使用麦克风，再重新开始语音输入。', yes: '打开系统设置' })) host.postMessage({ action: 'settings' }); return; } toast(refused(e), 'note'); }
}
// 松开：再收一小会儿尾音，识别完整句以后发送
async function end(quiet = false) {
  const me = now; if (!me || me.done) return; if (me.state === 'open' && !me.ctx) { shut(me); now = null; call('cancel').catch(() => {}); return emit(); } me.state = 'end'; emit(); await new Promise(r => setTimeout(r, quiet ? 0 : 220)); me.done = true; const left = me.queue; shut(me); me.queue = left; me.gone = false;
  try { while (me.queue.length) await new Promise(r => setTimeout(r, 25)); await me.flow?.catch(() => {}); const v = await call(quiet ? 'cancel' : 'stop'); if (now === me) now = null; if (!quiet) { for (const x of v.earlier || []) heard(x, me); heard(v, me); } } catch (e) { fail(e); } finally { if (now === me) now = null; emit(); }
}
function cancel() { const me = now; if (!me) return; now = null; me.cut = me.done = true; me.queue = []; shut(me); call('cancel').catch(() => {}); emit(); }
/* 当前剧情里的人物优先写进词表，其余由服务端补上 */
function names() { const A = window.STUDIO_DOC, out = new Set(); try { if (window.STUDIO_WORKSHOP_NAV?.isOpen?.() === false) for (const t of Object.values(A.S.doc.talks || {}).slice(0, 400)) out.add(A.speaker(t)); } catch { /* 剧本没打开 */ } return [...out].filter(n => n && !['旁白', '主角'].includes(n)).slice(0, 24); }

/* ── 按法 ── 按住说话，点一下连续对话，再点一下结束 */
let down = 0, held = false;
function press() { if (now?.free) { held = false; return end(); } if (now) return; held = true; down = performance.now(); begin(false); }
function release() { if (!held) return; held = false; const me = now; if (!me) return; if (performance.now() - down > TAP) return end(); me.free = true; if (me.live !== undefined) start(me).then(v => { me.live = v.live; }).catch(() => {}); emit(); }
document.addEventListener('pointerdown', e => { const b = e.target.closest?.('[data-mic]'); if (!b || e.button) return; e.preventDefault(); e.stopPropagation(); press(); }, true); addEventListener('pointerup', release, true); addEventListener('pointercancel', release, true);
document.addEventListener('click', e => { if (e.target.closest?.('[data-mic]')) { e.preventDefault(); e.stopPropagation(); if (!e.detail) { if (now) end(); else begin(true); } } }, true);
/* Mac 按着 ⌘ 时收不到别的键的松开，所以松开任意一个组合键都算 */
addEventListener('keydown', e => { if (e.code !== 'Space' || !e.shiftKey || !(e.metaKey || e.ctrlKey)) { if (e.key === 'Escape' && now) { e.preventDefault(); e.stopImmediatePropagation(); cancel(); } return; } e.preventDefault(); e.stopImmediatePropagation(); if (!e.repeat) press(); }, true);
addEventListener('keyup', e => { if (held && (e.code === 'Space' || ['Meta', 'Control', 'Shift'].includes(e.key))) release(); }, true); addEventListener('blur', () => { if (held) { held = false; end(); } });
window.DeskVoice = { begin, end, cancel, install, look, get now() { return now; } };
})();
