/* 播放时的声音 ── 与原版相同的四条声道：音乐、场景环境声、人声各只有一首，音效和界面音可以叠放。
   换音乐没有交叉淡化：旧的留到新的读好，新的用一秒升起来。换场时这一句只要带声音，四条声道就一起在半秒里收掉。
   响度按游戏的默认设置（分类 5、总音量 5，共四分之一），总音量在预览菜单里调。 */
(() => {
'use strict';
const clamp = v => Math.max(0, Math.min(1, Number(v) || 0)), ids = v => Array.isArray(v) ? v.map(Number).filter(Number.isFinite) : [], SEASON = [2, 27, 10201];
class AudioPlayer {
  /* getUrl(编号, 不提示) 文件地址；getInfo(编号) 声音表里的一行（type、volume）；getCues() 编辑器自己的配乐与音效；getRow(对话) 对话；getScene(背景) 背景；
     getGroup() 事件配乐的编号；volume() 总音量 0–10 */
  constructor(options) { this.options = options; this.reset(); }
  reset() { this.bgm = this.scene = this.voice = null; this.sfx = []; this.waiting = null; this.plan = null; this.lastTalk = null; this.place_ = null; this.failed = null; this.waited = []; }
  get gain() { return .5 * Math.max(0, Math.min(10, this.options.volume?.() ?? 5)) / 10; }
  level(id, volume) { const own = Number(volume); if (volume !== undefined && volume !== null && Number.isFinite(own) && own !== 1) return clamp(own); const v = Number(this.options.getInfo?.(id)?.volume); return v > 0 ? clamp(v) : 1; }

  /* ── 一条声音 ── k 是淡入淡出的系数 */
  make(url) { const audio = this.options.createAudio ? this.options.createAudio(url) : new Audio(url); globalThis.window?.StudentAgeAudioFocus?.track(audio); return audio; }
  tune(v) { v.audio.volume = clamp(v.level * v.k * this.gain); }
  fade(v, to, seconds, then) { clearInterval(v.timer); if (!(seconds > 0)) { v.k = to; this.tune(v); return then?.(); } const from = v.k; let start = Date.now(), gone = 0; v.timer = setInterval(() => { const t = Date.now(); gone += (t - start) / 1000 * (this.options.rate?.() || 1); start = t; const p = Math.min(1, gone / seconds); v.k = from + (to - from) * p; this.tune(v); if (p === 1) { clearInterval(v.timer); then?.(); } }, 30); }
  open(url, { level = 1, loop = false, rise = 0, top = 1, key = '' }) { const audio = this.make(url), v = { audio, url, level, k: rise ? 0 : top, key, timer: 0 }; audio.loop = loop; this.tune(v); v.rise = () => { if (rise) this.fade(v, top, rise); }; return v; }
  halt(v, seconds = 0) { if (!v) return; if (!seconds) { clearInterval(v.timer); v.audio.pause(); return; } v.k *= .5; this.tune(v); this.fade(v, 0, seconds, () => v.audio.pause()); }
  warn(text) { this.options.onWarning?.(text); }

  /* ── 这一句带什么声音 ── kind：music、sound、end（-1）、none */
  line(id) {
    const cues = this.options.getCues?.() || {}, own = (cues.bgm || []).find(g => ids(g.talkIds).includes(Number(id))), row = this.options.getRow?.(id) || {}, kept = Number(cues.nativeAudio?.[id]) || 0, raw = kept || Number(row.audio) || 0, info = raw > 0 ? this.options.getInfo?.(raw) : null, type = Number(info?.type) || (raw > 0 ? 1 : 0), sfx = (cues.sfx?.[id] || []).slice();
    const music = own && Number(own.audioId) ? { id: Number(own.audioId), volume: own.volume, loop: own.loop !== false, key: 'cue:' + own.id + ':' + own.audioId, start: ids(own.talkIds)[0] === Number(id) } : !own && raw > 0 && type === 1 ? { id: raw, loop: true, key: 'line:' + raw, start: true } : null;
    if (raw > 0 && type === 2 && !sfx.some(c => Number(c.audioId) === raw)) sfx.push({ audioId: raw }); const plain = sfx.length === 1 && (sfx[0].volume === undefined || Number(sfx[0].volume) === 1);
    return { music, sfx, fx: Number(row.screenEffect?.[0]) || 0, end: raw === -1, loud: !!(music?.start || raw || plain), blank: 'content' in row && !String(row.content || '').trim(), bg: Number(row.bg) || 0, vocals: Array.isArray(row.vocals) ? row.vocals : [] };
  }
  /* covered：CG、漫画开着时换背景不走换场，音乐不停。
     沿着经过的对话推算此刻该放什么。空白对话不算；第一句没有指定声音时，从事件配乐里随机放。
     end（-1）不起曲也不停曲，只记下剧情结束后立即换回平时音乐，直到又有一句起曲；与换场同在一句时，曲目随转场停下 */
  step(plan, id) {
    const l = this.line(id); if (l.blank) return plan; const known = l.bg > 0 && (!this.options.getScene || !!this.options.getScene(l.bg)), moves = !plan.covered && (l.bg === -1 || l.bg === -2 || known && l.bg !== plan.bg), next = { ...plan, first: false, covered: [4015, 4016, 4019].includes(l.fx) || plan.covered && l.fx !== 4017, end: l.end || (l.music?.start ? false : plan.end) }, cut = moves && !plan.first && l.loud; if (cut) next.music = null; if (known) next.bg = l.bg;
    if (l.music && !(cut && l.end && !l.music.start)) next.music = l.music; else if (plan.first && !l.loud) next.music = { group: true, key: 'group' }; return next;
  }
  follow(id, trace) { const path = trace?.length ? trace : [...(this.path || []), id], done = this.path || [], more = this.plan && path.length === done.length + 1 && done.every((v, i) => v === path[i]); let plan = more ? this.plan : { first: true, music: null, bg: 0, end: false }; for (const t of more ? path.slice(-1) : path) plan = this.step(plan, t); if (!(more || path.join() === done.join() && this.plan)) this.plan = null; this.path = path.slice(); return this.plan = plan; }

  /* ── 音乐 ── */
  music(track) {
    if (!track) { this.waiting = this.cancel(); this.halt(this.bgm); this.bgm = null; return; }
    if (track.group) { if (this.bgm?.key === 'group' || this.waiting?.key === 'group') return; return this.shuffle(); }
    const url = this.options.getUrl(track.id), level = this.level(track.id, track.volume), now = this.bgm; if (url && now?.url === url && now.key !== 'group') { this.waiting = this.cancel(); now.key = track.key; now.level = level; now.audio.loop = track.loop !== false; this.tune(now); return; }
    if (url && this.waiting?.url === url || this.failed === track.key + url || !url && this.options.loading?.()) return; if (!url) { this.failed = track.key + url; return this.warn(now ? '本句背景音乐未能读取，继续播放上一首音乐。' : '本句背景音乐未能读取，请检查对应素材。'); }
    this.change(url, { level, loop: track.loop !== false, key: track.key });
  }
  cancel() { if (this.waiting) { this.waiting.dead = true; this.waiting.audio.pause(); } return null; }
  /* 旧的一直放到新的真正开始；新的打不开就不动旧的 */
  change(url, { level, loop, key }, ended) {
    this.waiting = this.cancel(); let v; const fail = e => { if (v?.dead || this.waiting !== v && v) return; this.waiting = null; this.failed = key + url; if (key === 'group') return; window.STUDIO_KEEP?.(v?.audio?.error || e); this.warn(this.bgm ? '本句背景音乐未能读取，继续播放上一首音乐。' : '本句背景音乐未能读取，请检查对应素材。'); }; try { v = this.open(url, { level, loop, rise: 1, key }); } catch (e) { return fail(e); } this.waiting = v;
    const start = () => { if (v.dead || this.waiting !== v) return v.audio.pause(); this.waiting = null; this.halt(this.bgm); this.bgm = v; this.failed = null; v.rise(); if (ended) v.audio.onended = () => { if (this.bgm === v) ended(); }; }; v.audio.addEventListener?.('error', fail, { once: true });
    try { const p = v.audio.play(); p?.then ? p.then(start, fail) : start(); } catch (e) { fail(e); }
  }
  shuffle(list = this.options.getGroup?.() || [], order = null) { const pool = list.filter(id => this.options.getUrl(id, true)); if (!pool.length) return this.music(null); const at = order === null ? Math.floor(Math.random() * pool.length) : order % pool.length, id = pool[at]; this.change(this.options.getUrl(id, true), { level: this.level(id), loop: false, key: 'group' }, () => this.shuffle(list, order === null ? null : at + 1)); }

  /* ── 剧情里的时机 ── */
  /* 开始预览：按已经走过的路线准备好 */
  prime(trace = []) { this.path = []; this.plan = null; if (trace.length) this.follow(trace.at(-1), trace); }
  /* 换场开始：这一句带声音时，所有声道一起收掉 */
  hush(id) { if (!this.line(id).loud) return; this.waiting = this.cancel(); for (const v of [this.bgm, this.scene, this.voice, ...this.sfx]) this.halt(v, .5); this.bgm = this.scene = this.voice = null; }
  /* 背景真正换掉的那一刻：放这个背景的环境声，不循环；编号不存在时什么都不变 */
  place(id) { id = Number(id) || 0; if (!(id > 0) || id === this.place_) return; this.place_ = id; const sound = Number(this.options.getScene?.(id)?.audio) || 0; if (!(sound > 0)) { this.halt(this.scene); this.scene = null; return; } const url = this.options.getUrl(sound, true); if (!url) return; this.halt(this.scene); this.scene = this.start(url, { level: this.level(sound), rise: 1 }); }
  start(url, spec) { let v; try { v = this.open(url, spec); v.audio.play()?.catch?.(() => {}); v.rise(); } catch { return null; } return v; }
  /* 文字开始出现的同时：音乐、音效、人声 */
  enter(id, trace = null) {
    const fresh = Number(id) !== this.lastTalk, plan = this.follow(Number(id), trace); this.music(plan.music); if (!fresh) return; this.lastTalk = Number(id); const l = this.line(id); this.sfx = this.sfx.filter(v => !v.audio.ended);
    for (const c of l.sfx) { const url = this.options.getUrl(Number(c.audioId)); if (!url) { this.warn('所选声音尚未读取到本地，无法试听。'); continue; } const v = this.start(url, { level: this.level(Number(c.audioId), c.volume) }); if (v) this.sfx.push(v); }
    const [who, loud] = l.vocals.map(Number); if (!l.vocals.length) return; if (who === -1) { this.halt(this.voice); this.voice = null; } else if (who === 0) { if (this.voice) { this.voice.level = clamp(loud); this.voice.k = 0; this.fade(this.voice, 1, 1); } } else { const url = this.options.getUrl(who); if (url) { this.halt(this.voice); this.voice = this.start(url, { level: Number.isFinite(loud) && loud !== -1 ? clamp(loud) : this.level(who), rise: .5, top: .5 }); } }
  }
  /* 界面音：读得到才响，读不到不提示 */
  tap(id, level = .5) { const url = this.options.getUrl(Number(id), true); if (url) this.start(url, { level }); }
  /* 剧情放完：环境声停下，音乐放到曲尾；标了“结束后换音乐”的换成平时的季节配乐 */
  finale() { this.halt(this.scene); this.scene = null; if (this.bgm && !this.plan?.end) { this.bgm.audio.loop = false; this.bgm.audio.onended = () => this.shuffle(SEASON, 0); return; } this.halt(this.voice); this.voice = null; this.shuffle(SEASON, 0); }
  retune() { for (const v of [this.bgm, this.waiting, this.scene, this.voice, ...this.sfx]) if (v) this.tune(v); }
  /* 还有音效没放完 */
  get busy() { return this.sfx.some(v => !v.audio.ended && !v.audio.paused && !v.audio.error); }
  pause() { this.waiting = this.cancel(); for (const v of [this.bgm, this.scene, this.voice, ...this.sfx]) v?.audio.pause(); }
  resume() { for (const v of [this.bgm, this.scene, this.voice, ...this.sfx]) if (v && !v.audio.ended) v.audio.play()?.catch?.(() => {}); }
  stop() { this.waiting = this.cancel(); for (const v of [this.bgm, this.scene, this.voice, ...this.sfx]) { if (!v) continue; clearInterval(v.timer); v.audio.onended = null; v.audio.pause(); } this.reset(); this.path = []; }
}
window.StudentAgeSound = { AudioPlayer };
})();
