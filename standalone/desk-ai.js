/* AI 助手：浮在页面上层的小窗，可拖动、可拉大小，能收成一条，也能放大成整页的对话界面。消息、工具操作和修改清单由后端逐条推来，这里只负责显示和操作。
   发送前先把未保存的修改写进模组，助手看到的就是作者眼前的内容；它改过的表随即接到当前页面上 */
(() => {
'use strict';
const D = window.Desk, M = window.DeskMap, { esc, ico, toast, fail, menu, ask, morph } = D, api = (path = '', data) => D.api('assistant' + path, data);
const S = { open: false, sid: null, items: [], links: [], sessions: [], settings: {}, keys: [], seq: 0, running: false, files: [], text: '', usage: null, ready: false, wide: false, ending: false, off: new Set(), grown: new Set() };
const pid = () => window.STUDIO_CURRENT_PROJECT?.() || null,project = () => (window.STUDIO_PROJECTS?.() || []).find(p => p.id === pid());
let root = null, stream = null, alive = false, pick = { link: null, model: null, effort: null }, mode = 'auto', work = 'story';

/* ── 名称 ── 工具名换成作者看得懂的说法 */
const HAN = /[\u3400-\u9fff]/, T = t => HAN.test(t) ? t : D.tableLabel(t), q = v => v ? `“${String(v).slice(0, 28)}”` : '', some = (v, unit) => { const n = Array.isArray(v) ? v.length : Number(v) || 0; return n ? ` ${n} ${unit}` : ''; };   // 不知道有几项时不写数目
const OPS = {
  read_guide: a => ['info', '查阅资料' + q(a.topic)], list_mods: () => ['box', '查看模组列表'], mod_overview: () => ['home', '查看模组全貌'], get_event: a => ['story', '阅读事件', ['EvtCfg', a.event]], 
  show_tutorial: a => ['help', '制作教程' + q(a.title)], read_errors: () => ['warn', '读取错误日志'], find: a => ['search', '搜索' + q(a.text)], list_persons: () => ['people', '查看人物'], list_commands: a => ['bolt', (a.kind === 'effect' ? '查找效果' : '查找条件') + q(a.query)], explain_commands: () => ['bolt', '核对条件与效果'], read_table: a => ['table', '读取' + T(a.name)], describe_table: a => ['table', '了解' + (a.name ? T(a.name) : '配置表')],
  create_events: a => ['plus', `新建${some(a.events, '个')}事件`], adopt_original: a => ['edit', '将原版事件加入模组', ['EvtCfg', a.event_id]], add_lines: (a, n) => ['plus', `${a.move ? '移动' : '添加'}${some(n, '句')}对话`, ['EvtCfg', a.event]], edit_line: () => ['edit', '修改对话'], set_options: a => ['branch', `设置${some(a.options, '个')}选项`], set_music: a => ['music', '设置背景音乐' + q(a.music)], score_event: a => ['music', '按原版规律配乐', ['EvtCfg', a.event]], suggest_staging: a => ['people', a.orders ? '调整演出' : a.apply ? '按原版习惯编排演出' : '查看演出建议', a.event && ['EvtCfg', a.event]], direct_event: (a, _, i) => ['eye', '看画面排演出', ['EvtCfg', /^\d+$/.test(a.event) ? a.event : /"event":\s*(\d+)/.exec(i.result || '')?.[1]]], review_event: a => ['check', '对照原版的习惯' + q(a.storyline), a.event && ['EvtCfg', a.event]],
  propose: a => ['spark', a.kind === '作者已说清' ? '核对作者的要求' : '提交' + (a.kind || '方案')], get_outline: () => ['steps', '阅读大纲'], write_chapters: () => ['steps', '按大纲编写'], remember: a => ['star', a.kind === 'habit' ? '记录习惯' : '记住规矩'], suggest_music: () => ['music', '挑选背景音乐'],
  delete_lines: a => ['trash', `删除${some(a.talk_ids, '句')}对话`], update_event: a => ['edit', '修改事件设置', ['EvtCfg', a.event]], order_events: a => ['next', `排列${some(a.events, '个')}事件的触发顺序`], delete_event: () => ['trash', '删除事件'], delete_records: a => ['trash', '删除' + Object.keys(a.remove || a.records || {}).slice(0, 3).map(T).join('、')], organize_events: () => ['folder', '整理剧情线'], save_records: a => ['edit', '修改' + Object.keys(a.set || a.remove || {}).slice(0, 3).map(T).join('、')], save_messages: a => ['phone', '编写短信' + q(a.sender)], save_post: a => ['star', '编写企鹅动态' + q(a.by)], list_external_dialogues: () => ['chat', '查看事件外对话'], save_person: a => ['people', '设置人物' + q(a.name)],
  create_external_dialogue: a => ['chat', '编写对话' + q(a.name)], create_switch: a => ['switch', '新建条件开关' + q(a.name)], 
  list_assets: a => ['image', '查找素材' + q(a.query)], import_assets: a => ['image', `导入${some(a.items, '个')}素材`], view_picture: () => ['image', '查看图片'], generate_image: a => ['image', '生成图片' + q(a.name)], generate_audio: a => ['music', '生成音频' + q(a.name)], image: () => ['image', '生成图片'], sound: () => ['music', '生成音频'], generated_files: () => ['folder', '查看生成的文件'], download_file: a => ['download', '下载素材' + q(a.name)], search_web: a => ['search', '搜索网页' + q(a.query)], search_images: a => ['search', '搜索图片' + q(a.query)], read_page: () => ['info', '读取网页'], cut_out: () => ['image', '去除背景'], prepare_portrait: a => ['people', '准备立绘' + q(a.person)], finish_portrait: () => ['check', '检查并导入立绘'], check_mod: () => ['check', '检查模组'], play_event: () => ['play', '试播事件'], usages: () => ['link', '查看引用位置'], list_switches: () => ['switch', '查看条件开关'],
  backup_mod: () => ['box', '备份模组'], create_mod: a => ['box', '新建模组' + q(a.name)], json_file: () => ['code', '读写 JSON 文件'], open_in_editor: a => ['jump', '在编辑器中打开', [a.table, a.id]], ask_user: () => ['chat', '向作者提问'], command: a => ['code', '运行命令', null, a.command], files: () => ['code', '修改文件'], web: a => ['search', '搜索网页' + q(a.query)], search: () => ['search', '搜索文件'], read: () => ['info', '读取文件'],
};
/* 表里没有的多半是编辑器以外的工具：有中文名称时用它的名称，只有英文名称时写在引号里，英文整句不放在这里 */
const outside = i => { const own = String(i.title || '').replace(/^使用工具\s*/, '') || (i.ours ? '' : i.name); return HAN.test(own) ? own : i.ours ? '使用编辑器工具' : '使用外部工具' + (/^[\w.:/-]{1,40}$/.test(own) ? q(own.replace(/^mcp__/, '').replace(/__/g, '：')) : ''); };
/* 请求许可时同样处理。整句的英文说明可能是唯一写明用途的地方，移到下面的详情里 */
const asks = i => { const own = /^使用工具\s+([^]+)$/.exec(i.title || '')?.[1]; if (!own || HAN.test(own)) return [i.title, i.detail]; const said = outside({ title: own }); return [said, said.includes('“') ? i.detail : [own, i.detail].filter(Boolean).join('\n')]; };
/* 对话写成剧本时参数里没有句数，以写入后返回的编号为准 */
const many = i => /"lineIds": \[([^\]]+)/.exec(i.result || '')?.[1].split(',').length || (Array.isArray(i.input?.lines) ? i.input.lines.length : 0);
const op = i => { const f = OPS[i.name], other = ['bolt', outside(i)]; try { return f ? f(i.input || {}, many(i), i) : other; } catch { return other; } };
/* 外部工具收到的内容逐项写明。各工具的叫法不同，常见的在这里；工具用英文写的说明不显示 */
const GIVEN = Object.fromEntries(Object.entries({ 命令: 'command cmd CommandLine', 位置: 'file_path filePath path Path absolute_path notebook_path dir_path TargetFile', 文件: 'files paths', 查找内容: 'pattern regex query Query search_term', 文件范围: 'glob include exclude type', 网址: 'url Url urls', 要求: 'prompt Prompt', 内容: 'content new_source CodeContent', 原文: 'old_string TargetContent', 改为: 'new_string ReplacementContent', 起始行: 'offset start_line StartLine', 行数: 'limit', 结束行: 'end_line EndLine', 所在文件夹: 'cwd Cwd workdir directory', 时限: 'timeout', 时长: 'seconds duration', 说明: 'description explanation reason' }).flatMap(([l, keys]) => keys.split(' ').map(k => [k, l])));
const given = v => Object.entries(v && typeof v === 'object' ? v : {}).filter(([k, x]) => x !== null && x !== '' && !(GIVEN[k] === '说明' && !HAN.test(x))).map(([k, x]) => `${GIVEN[k] || '其他内容'}：${typeof x !== 'object' ? x : Array.isArray(x) && x.every(y => typeof (y?.content ?? y) !== 'object') ? x.map(y => y?.content ?? y).join('、') : JSON.stringify(x)}`).join('\n').slice(0, 3000);

/* ── 正文 ── 只认常用的几种写法，其余原样显示 */
function md(text) {
  const inline = s => esc(s).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>').replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>');
  const out = [], lines = String(text || '').split('\n'); let list = null, para = [];
  const flush = () => { if (para.length) { out.push(`<p>${para.map(inline).join('<br>')}</p>`); para = []; } if (list) { out.push(`<${list.t}>${list.rows.map(r => `<li>${inline(r)}</li>`).join('')}</${list.t}>`); list = null; } };
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i]; let m; if (/^\s*```/.test(l)) { flush(); const code = []; while (++i < lines.length && !/^\s*```/.test(lines[i])) code.push(lines[i]); out.push(`<pre>${esc(code.join('\n'))}</pre>`); continue; }
    if (/^\s*\|.*\|\s*$/.test(l) && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1] || '')) { flush(); const row = x => x.trim().slice(1, -1).split('|').map(c => c.trim()), head = row(l), body = []; i++; while (/^\s*\|.*\|\s*$/.test(lines[i + 1] || '')) body.push(row(lines[++i])); out.push(`<div class="ai-t"><table><tr>${head.map(c => `<th>${inline(c)}</th>`).join('')}</tr>${body.map(r => `<tr>${r.map(c => `<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</table></div>`); continue; }
    if ((m = /^#{1,4}\s+(.*)/.exec(l))) { flush(); out.push(`<h4>${inline(m[1])}</h4>`); } else if ((m = /^\s*(?:[-*•]|(\d+)[.、)])\s+(.*)/.exec(l))) { if (para.length) flush(); const t = m[1] ? 'ol' : 'ul'; if (list && list.t !== t) flush(); (list ||= { t, rows: [] }).rows.push(m[2]); } else if (/^\s*(---+|\*\*\*+)\s*$/.test(l)) { flush(); } else if (!l.trim()) flush(); else if (list && /^\s{2,}/.test(l)) list.rows[list.rows.length - 1] += ' ' + l.trim(); else { if (list) flush(); para.push(l); }
  }
  flush(); return out.join('');
}
const fileURL = path => '/api/assistant/file?' + new URLSearchParams({ session: S.sid, path, token: window.STUDIO_TOKEN }), size = n => n > 1048576 ? Math.round(n / 104857.6) / 10 + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';

/* ── 一条条画 ── 连续的操作并成一组，只露出最近几项 */
const VERB = { add: '新增', edit: '修改', cut: '删除' }, tally = rows => ['add', 'edit', 'cut'].map(v => [v, rows.filter(r => r.verb === v).length]).filter(x => x[1]).map(([v, n]) => `<i class="${v}">${v === 'add' ? '+' : v === 'cut' ? '−' : '~'}${n}</i>`).join(' ');
function changes(i, k) {
  const parts = Object.entries(i.counts).filter(([t]) => t !== 'editor-state').map(([t, c]) => `${esc(T(t))} <span class="num">${['add', 'edit', 'cut'].filter(v => c[v]).map(v => `<i class="${v}">${v === 'add' ? '+' : v === 'cut' ? '−' : '~'}${c[v]}</i>`).join(' ')}</span>`), rows = i.rows.slice(0, S.grown.has(k) ? 200 : 4);
  return `<article class="ai-chg${i.undone ? ' off' : ''}"><header>${ico(i.undone ? 'undo' : 'check')}<strong>${i.undone ? '本轮修改已撤回' : '本轮修改'}</strong><small>${[...parts.slice(0, 5), ...(i.also || []).slice(0, 4).map(esc)].join('　')}</small></header>${rows.length && !i.undone ? `<div>${rows.map(r => `<button type="button" data-a="go" data-table="${r.table}" data-id="${esc(r.id)}" ${r.verb === 'cut' ? 'disabled' : ''}><em class="${r.verb}">${VERB[r.verb]}</em><strong>${esc(r.name || '未命名')}</strong><small>${esc(T(r.table))}</small></button>`).join('')}${i.rows.length > rows.length ? `<button type="button" class="more" data-a="grow" data-k="${k}">展开全部 ${i.rows.length} 条</button>` : ''}</div>` : ''}${i.kept ? `<p>${i.kept} 条内容在此之后又被修改过，已保留现状。</p>` : ''}<footer><button type="button" class="quiet" data-a="undo" data-turn="${i.turn}">${ico(i.undone ? 'redo' : 'undo')}${i.undone ? '恢复本轮修改' : '撤回本轮修改'}</button></footer></article>`;
}
/* 方案、思路和大纲 ── 大纲就是大纲页上的那些卡片，在这里改也一样保存。没来得及答复的，之后仍可确认 */
const YES = { yes: '已确认', write: '已确认，逐章编写', only: '已确认，暂不编写' }, whole = i => !!i.options?.some(o => o.id === 'write');
function proposal(i) {
  const wait = !('answer' in i), late = !wait && !i.answer && !S.running, plan = i.form === 'plan', act = wait ? 'answer' : 'late', ways = whole(i) ? i.options : [{ id: 'yes', label: plan ? '确认' + i.kind : '确认大纲' }, { id: 'no', label: '不采用' }];
  const keys = wait || late ? `<div class="ai-pa"><div class="ai-pb">${ways.map((o, n) => `<button type="button" ${n ? '' : 'class="primary"'} data-a="${act}" data-ask="${i.id}" data-v="${o.id}">${esc(o.label)}</button>`).join('')}</div>${whole(i) ? '<p class="ai-pn">逐章编写，写完一章保存一章，可随时停止</p>' : ''}<form data-ask="${i.id}" ${late ? 'data-late' : ''}><input placeholder="输入修改意见" aria-label="修改意见"><button type="submit" class="quiet" aria-label="提交修改意见">${ico('next')}</button></form></div>` : `<p class="ai-pr">${ico(i.answer in YES ? 'check' : i.answer === 'no' ? 'x' : 'edit')}${esc(YES[i.answer] || (i.answer === 'no' ? '未采用' : i.answer ? '修改意见：' + i.answer : '未答复'))}</p>`;
  return `<article class="ai-ask ai-pp${wait || late ? plan ? '' : ' sheet' : ' off'}"><header><em>${esc(i.kind)}</em><strong>${esc(i.title === i.kind ? '' : i.title)}</strong>${plan ? '' : `<button type="button" class="icon-button bare" data-a="outline" data-id="${i.outline}" aria-label="在大纲页中打开" data-tip="在大纲页中打开">${ico('jump')}</button>`}</header>${plan ? `<div class="ai-say">${md(i.text)}</div>` : wait || late ? `${i.problems?.length ? `<p class="ai-pw">${ico('warn')}仍有 ${i.problems.length} 处无法触发，已标在对应章节上。</p>` : ''}<div class="ai-ol" data-keep data-key="ol${i.id}" data-outline="${i.outline}"></div>` : `<p class="ai-pt">共 ${i.row?.events?.length || 0} 章：${esc((i.row?.events || []).slice(0, 6).map(e => e.title || '未命名').join('、'))}${(i.row?.events || []).length > 6 ? ' 等' : ''}</p>`}${keys}</article>`;
}
/* 卡片画好以后，把可编辑的大纲装进去；同一处只装一次 */
function plant() { for (const n of root.querySelectorAll('.ai-ol[data-outline]:not([data-live-on])')) { n.setAttribute('data-live-on', ''); D.need('outline').then(() => { if (n.isConnected) return D.outline.mount(n, { project: project(), id: n.dataset.outline }); }).then(() => { const list = root.querySelector('.ai-list'), card = n.closest('section'); if (stick && card) list.scrollTop = Math.min(list.scrollHeight - list.clientHeight, card.offsetTop - list.offsetTop - 10); }).catch(fail); } }
/* 大纲要先把眼前改过的内容写进模组，助手收到的才是这一版 */
async function decide(i, v) { if (i?.form !== 'outline') return; D.commit(); if (!(v in YES)) return void await D.save.run({ quiet: true }); await D.need('outline'); await D.outline.agree(project(), String(i.outline)); }
/* 已经没有回复在等这张卡片：答复仍记在卡片上，确认并编写随即开始，方案与意见写成一条消息交给助手 */
async function later(i, v) {
  const name = i.title === i.kind ? '' : `《${i.title}》`, mark = v => { (S.items.find(x => x.id === i.id) || i).answer = v; draw(); }; await decide(i, v); mark(v);
  try { if (v === 'write') await begin({ action: 'write', outline: i.outline }); await api('/answer', { id: S.sid, ask: i.id, value: v }); } catch (e) { mark(''); throw e; }
  if (!['write', 'only', 'no'].includes(v)) return send(v === 'yes' ? `确认${i.kind}${name}，${i.kind === '思路' ? '开始拟定大纲' : '开始编写'}。` : `对${i.kind}${name}的修改意见：${v}`);
}
/* 剧本排成便于阅读的样子：场次作小标题，写明地点与气氛；选项下的内容缩进；写给编辑器的说明用小字 */
const SCRIPT = /^【\s*第\s*\S+\s*场\s*】/, WHO = /^([^：:（()）“”「」，。！？!?、…\s]{1,12}(?:、[^：:（()）“”「」，。！？!?、…\s]{1,12})*)\s*(?:[（(]([^（）()]*)[）)])?\s*[：:]\s*(?=\S)/, TELLS = /[说道问答着想喊叫是写字下起有了到出成]$/;
function script(text) {
  const out = []; let head = null;
  for (const line of String(text || '').split('\n')) {
    let signs = []; const said = line.replace(/【\s*([^：:【】]+?)\s*(?:[：:]\s*([^【】]*?)\s*)?】/g, (_, k, v) => { signs.push([k, v || '']); return ''; }).trim(), deep = Math.min(4, (line.length - line.trimStart().length) >> 1);
    if (/^第\s*\S+\s*场$/.test(signs[0]?.[0])) out.push(head = { name: signs.shift()[0] }); if (said) head = null;
    if (head) signs = signs.filter(([k, v]) => k !== '背景' && k !== '气氛' || (head[k] = v.split(/[／/]/).slice(0, 2).join('，'), false)); if (!said && !signs.length) continue;
    const pick = /^[-*•]\s*/.exec(said), by = !pick && WHO.exec(said), who = by && (by[2] || !TELLS.test(by[1]) && !(/\d$/.test(by[1]) && /^\d/.test(said.slice(by[0].length)))) ? by : null;   // “黑板上写着：”和“早上7:30”仍是旁白
    out.push(`<p class="${pick ? 'pick' : said ? '' : 'sign'}"${deep ? ` style="--d:${deep}"` : ''}>${who ? `<b>${esc(who[1])}</b>${who[2] ? `<em>${esc(who[2])}</em>` : ''}` : ''}${esc(said.slice((pick || who || [''])[0].length))}${signs.map(([k, v]) => `<small>${esc(v ? k + '：' + v : k)}</small>`).join('')}</p>`);
  }
  return out.map(x => x.name ? `<h5>${esc(x.name)}<small>${[x['背景'], x['气氛']].filter(Boolean).map(esc).join('　')}</small></h5>` : x).join('');
}
/* ── 按大纲编写 ── 一次编写是一张卡片，从头跟到尾：每章一行，写到哪一步、写成以后的打开、撤回与重写都在这一行。途中的操作、修改记录与答复过的确认都收在卡片里，不另外列出。
   一章可以有几版：turn 是模组中的一版，below 是它替换掉的，ahead 是撤回的。重写时原有的一版留在模组里，写成后才替换；没有写成的记在 again，继续编写时接着写。
   每一步的说法，以及章号底色铺到的位置 */
const REST = new Set(['wait', 'done', 'gone']), STEPS = {
  wait: r => r.text ? ['已有正文，待写入', .55] : ['待编写', 0], write: r => r.at ? [`正在补写第 ${r.at} 场，共 ${r.of} 场`, .3 + .25 * r.at / r.of] : ['正在编写', .16], try: () => ['正在核对', .6], read: () => ['正在通读', .7], mend: r => [r.count ? `正在修改 ${r.count} 处` : '正在修改', .8],
  ask: () => ['等待确认', .88], put: () => ['正在写入模组', .95], look: r => ['已写入，正在核对' + (r.look?.saw === false ? '演出' : '画面'), 1], done: r => [[r.look?.count && r.left?.length && r.lines ? '' : '已写入', r.lines ? r.lines + ' 句' : '', r.look?.missed ? '画面未核对' : ''].filter(Boolean).join('，'), 1], gone: () => ['已撤回', 0],
};
/* 核对画面时改过的几处：哪一句，谁做了什么，下面一行是那一句的开头。逐条列出的最多十二处，其余只写数目 */
const sights = v => v.said.map(t => { const m = /^(第 \d+ 句)“([^]*)”(等 \d+ 句)?：([^]+?)。?$/.exec(t); return m ? `<p><i class="num">${m[1]}</i><b>${esc(m[4])}</b><small>${esc(m[2])}${m[3] ? '　' + m[3] : ''}</small></p>` : `<p><b>${esc(t)}</b></p>`; }).join('') + (v.count > v.said.length ? `<p><small>另有 ${v.count - v.said.length} 处</small></p>` : '');
const inside = x => x.of ? ['tool', 'changes', 'think'].includes(x.k) : x.k === 'ask' && 'answer' in x && SCRIPT.test(x.detail || '');
const writes = () => S.running && S.items.findLast(x => x.k === 'write' && x.state === 'run') || null, current = i => i.rows.find(r => !REST.has(r.state)) || i.rows.find(r => r.state === 'wait'), leftover = i => `处理按大纲《${i.title}》编写后的待处理事项。`;
/* 从第一章连着写时说明写到第几章，只写其中几章时说明完成了几章 */
const inTurn = i => i.rows.every((r, n) => r.n === n + 1);
function far(i, live) { const all = i.rows.length, done = i.rows.filter(r => r.state === 'done' || r.state === 'look'), r = live && inTurn(i) && current(i); return r ? `第 ${r.n} 章，共 ${all} 章` : done.length === all ? `共 ${all} 章，${done.reduce((n, r) => n + (r.lines || 0), 0)} 句` : all > 1 ? `已完成 ${done.length} 章，共 ${all} 章` : ''; }
function writing(i, k) {
  const live = i === writes(), redo = !live && i.again && i.rows.find(r => r.key === i.again.key), full = !redo && i.rows.every(r => r.state === 'done'), wait = i.rows.filter(r => r.state !== 'done' && r.state !== 'gone').length, since = S.items.slice(k + 1), off = S.running ? 'disabled' : '';
  const row = r => {
    const state = REST.has(r.state) || live ? r.state : r.state === 'look' ? 'done' : 'wait', on = !REST.has(state), there = state === 'done' || state === 'look', key = i.id + '.' + r.key, open = !!r.text && S.grown.has(key), [say, part] = (STEPS[state] || STEPS.write)(r), title = esc(r.title || '未命名'), seen = state === 'done' && !open && r.look?.count ? r.look : null, more = !!seen && S.grown.has(key + '.look');
    const keys = (r.text && (open || !r.held) ? `<button type="button" class="quiet" data-a="grow" data-k="${esc(key)}" aria-expanded="${open}">${open ? '收起正文' : '查看正文'}</button>` : '')
      + (seen ? `<button type="button" class="quiet seen" data-a="grow" data-k="${esc(key)}.look" aria-expanded="${more}" aria-label="${seen.saw ? '画面' : '演出'}调整 ${seen.count} 处">${ico('eye')}<span>${seen.saw ? '画面' : '演出'}调整 </span>${seen.count}<span> 处</span></button>` : '')
      + (there && r.event ? `<button type="button" class="icon-button bare" data-a="go" data-table="EvtCfg" data-id="${esc(r.event)}" aria-label="打开剧本" data-tip="打开剧本">${ico('jump')}</button>` : '')
      + ((r.turn || r.ahead?.length) && (there || state === 'gone') ? `<button type="button" class="icon-button bare" data-a="chapter" data-k="${k}" data-v="${esc(r.key)}" aria-label="更多操作" aria-haspopup="menu" data-tip="${live ? '停止编写后可撤回或重写' : '更多操作'}" ${S.running ? 'aria-disabled="true"' : ''}>${ico('more')}</button>` : '');
    return `<li class="${on ? 'on' : state}${open || more ? ' open' : ''}${r.fresh ? ' fresh' : ''}" data-key="${esc(r.key)}"><div class="ai-r"><b class="num" style="--p:${part}"><span>${r.n}</span></b><div><strong${title.length > 14 ? ` data-tip="${title}"` : ''}>${title}</strong><small>${on ? `<i class="${state === 'ask' ? 'dot' : 'spinner'}"></i>` : ''}${esc(r.note || say)}${r === redo ? '，重写未完成' : state === 'done' && r.left?.length ? `，待处理 ${r.left.length} 项` : ''}</small></div>${keys}</div>${open ? `<div class="ai-tx" data-key="text">${script(r.text)}</div>` : more ? `<div class="ai-tx ai-lk" data-key="look">${sights(seen)}</div>` : ''}</li>`;
  };
  /* 待处理的内容前面标出是哪一章，说的是同一件事时只列一次；撤回的章不再列出。较长的先显示三行 */
  const about = (name, t) => { const m = /^(?:[\u3400-\u9fff]{2}：)?“([^”]+)”(?:(?:的触发设置)?：|(?![、“]))([^]+)$/.exec(t); return m && (name ? m[1] === name : i.rows.some(r => r.title === m[1])) ? about(m[1], m[2]) : [name, t]; };
  const told = live ? [] : [...i.rows.flatMap(r => (r.left || []).map(t => about(r.title, t))), ...(i.left || []).map(t => about('', t))].filter(([n]) => !i.rows.some(r => r.title === n && r.state !== 'done')), left = [...new Map(told.map(x => [x.join('\n'), x])).values()], all = S.grown.has('w' + k);
  const rest = left.length ? `<div class="ai-wl${all ? ' all' : ''}" data-key="left"><header><h4>待处理 ${left.length} 项</h4>${since.some(x => x.k === 'user' && x.text === leftover(i)) ? '<small>已交给助手处理</small>' : `<button type="button" class="quiet" data-a="leftover" data-k="${k}" ${off}>${ico('spark')}交给助手处理</button>`}</header><ul>${left.slice(0, all ? undefined : 3).map(([n, t]) => `<li>${n ? `<b>${esc(n)}</b>` : ''}${esc(t)}</li>`).join('')}</ul>${!all && (left.length > 3 || left.some(([, t]) => t.length > 70)) ? `<button type="button" class="quiet more" data-a="grow" data-k="w${k}">展开全部 ${left.length} 项</button>` : ''}</div>` : '';
  const foot = live ? `<button type="button" data-a="stop" ${S.ending ? 'disabled' : ''}>${S.ending ? '正在停止' : '停止编写'}</button><small>已写成的章与正在编写的正文均保留</small>`
    : (wait || redo) && !since.some(x => x.k === 'write' && x.outline === i.outline) ? `<button type="button" class="primary" data-a="onward" data-k="${k}" ${off}>继续编写</button><small>${esc(i.why || (redo ? `“${redo.title || '未命名'}”${redo.state === 'done' ? '的原有内容不变' : '尚未重写'}` : `尚有 ${wait} 章`))}</small>` : `<small>${esc(i.why || (i.rows.some(r => r.turn || r.ahead?.length) ? '每章可单独撤回或重写' : '没有写入内容'))}</small>`;
  return `<article class="ai-wr${live ? ' live' : full ? ' full' : ''}"><header>${ico(full ? 'check' : 'steps')}<strong>按大纲编写《${esc(i.title)}》</strong><small class="num">${far(i, live)}</small></header><ol data-key="rows">${i.rows.map(row).join('')}</ol>${rest}<footer>${foot}</footer></article>`;
}
function one(i, k) {
  if (i.k === 'user') return `<div class="ai-me">${i.files?.length ? `<div class="ai-fs">${i.files.map(f => f.type === 'image' ? `<img src="${esc(fileURL(f.path))}" alt="${esc(f.name)}" loading="lazy" data-a="zoom">` : f.type === 'audio' ? `<audio controls preload="none" src="${esc(fileURL(f.path))}" aria-label="${esc(f.name)}" style="width:250px;max-width:100%;height:34px"></audio>` : `<span>${ico('clip')}${esc(f.name)}</span>`).join('')}</div>` : ''}${i.text ? `<p>${esc(i.text).replace(/\n/g, '<br>')}</p>` : ''}</div>`;
  if (i.k === 'text') return `<div class="ai-say">${md(i.text)}</div>`;
  if (i.k === 'think') { const open = S.grown.has(k), live = S.running && k === S.items.length - 1; return `<div class="ai-th${live ? ' live' : ''}"><button type="button" data-a="grow" data-k="${k}">${ico('down')}<span>${live ? '正在思考' : '思考过程'}</span></button>${open ? `<div>${md(i.text)}</div>` : ''}</div>`; }
  if (i.k === 'plan') return `<ul class="ai-plan">${i.items.map(x => `<li class="${x.status}"><i></i>${esc(x.text)}</li>`).join('')}</ul>`;
  if (i.k === 'image') return `<figure class="ai-img"><img src="${esc(fileURL(i.path))}" alt="生成的图片" loading="lazy" data-a="zoom"><figcaption><button type="button" class="quiet" data-a="use" data-k="${k}">${ico('download')}导入模组</button></figcaption></figure>`;
  if (i.k === 'audio') return `<figure class="ai-aud"><strong>${ico('music')}${esc(i.name || '生成的音频')}</strong><audio controls preload="metadata" src="${esc(fileURL(i.path))}"></audio></figure>`;
  if (i.k === 'ask' && i.form) return proposal(i); if (i.k === 'memory') return `<p class="ai-mem${i.gone ? ' off' : ''}">${ico('star')}<span>${i.gone ? '已撤销' : i.kind === 'habit' ? '已记录习惯' : '已记住'}：${esc(i.text)}${i.scope && i.scope !== 'all' ? '（仅当前模组）' : ''}</span><button type="button" class="text-button" data-a="forget" data-id="${esc(i.id)}" data-v="${i.gone ? 'restore' : 'delete'}">${i.gone ? '恢复' : '撤销'}</button></p>`;
  if (i.k === 'write') return writing(i, k);
  if (i.k === 'ask') {
    const [title, detail] = asks(i), wait = !('answer' in i), text = SCRIPT.test(detail || ''), other = text ? '修改意见' : '其他答案', main = n => n || i.free && !text ? '' : i.danger ? 'danger-text' : 'primary', was = text && S.items.slice(0, k).findLast(x => x.k === 'ask' && x.title === i.title && x.answer), why = was && !was.options.some(o => o.id === was.answer) ? '已按意见修改：' + was.answer : i.reason;
    const keys = wait ? `<div class="ai-pb">${i.options.map((o, n) => `<button type="button" class="${main(n)}" data-a="answer" data-ask="${i.id}" data-v="${esc(o.id)}">${esc(o.label)}${o.note ? `<small>${esc(o.note)}</small>` : ''}</button>`).join('')}</div>${i.free ? `<form data-ask="${i.id}"><input placeholder="输入${other}" aria-label="${other}"><button type="submit" class="quiet" aria-label="提交">${ico('next')}</button></form>` : ''}` : `<small>${esc(i.answer ? i.options.find(o => o.id === i.answer)?.label || i.answer : '未作答')}</small>`;
    return `<article class="ai-ask${wait ? text ? ' sheet' : '' : ' off'}${i.danger ? ' danger' : ''}"><strong>${esc(title)}</strong>${why ? `<p>${esc(why)}</p>` : ''}${text ? `<div class="ai-tx">${script(detail)}</div><div class="ai-pa">${keys}</div>` : (detail ? `<pre>${esc(detail)}</pre>` : '') + keys}</article>`;
  }
  if (i.k === 'tutorial') return `<article class="ai-tut"><header>${ico('help')}<strong>${esc(i.title)}</strong><small>共 ${i.steps.length} 步</small></header><ol>${i.steps.map(s => `<li><b>${esc(s.title || s.label)}</b><small>${esc(s.label)}</small></li>`).join('')}</ol><button type="button" class="primary" data-a="tut" data-k="${k}">${ico('play_')}开始教程</button></article>`;
  if (i.k === 'changes') return changes(i, k); if (i.k === 'error') return `<div class="ai-err">${ico('warn')}<p>${esc(window.STUDIO_WORDS(i.text, '工具返回错误，未能完成回复。'))}</p>${/登录/.test(i.text) ? `<button type="button" data-a="login">登录</button>` : ''}${retry(k)}</div>`; return `<p class="ai-note">${esc(i.text ? window.STUDIO_WORDS(i.text, '部分操作未能完成。') : '')}</p>`;
}
/* 编写途中断开的，重试就是接着写；已经接着写过的不再显示 */
const retry = k => { const at = S.items.findLastIndex((x, n) => n < k && !inside(x)), i = S.items[at]; return i?.k !== 'write' ? '<button type="button" data-a="retry">重试</button>' : i.state === 'stop' && (i.again || i.rows.some(r => r.state === 'wait')) ? `<button type="button" data-a="onward" data-k="${at}">重试</button>` : ''; };
/* 这些外部工具完成后只回一句英文说明，不是内容，不显示 */
const REMARK = /^(?:files|TodoWrite|Task(?:Create|Update|Stop)|KillShell|Skill|ToolSearch|(?:Enter|Exit)PlanMode)$/;
/* 展开一项操作：没做成的写原因，改过内容的逐条列出，其余只是查看 */
/* 退回给助手自行补正的步骤不需要作者处理，不当作错误，也不显示写给助手的提示 */
const FIRST = /^\{"error": "尚未(提交|写入|生成)/, retold = x => x.status === 'bad' && x.ours && (/"code": "(bad_argument|read_first|changed|conflict)"/.test(x.result || '') || FIRST.test(x.result || '') || S.items.slice(S.items.indexOf(x) + 1).some(y => y.k === 'tool' && y.name === x.name && y.status === 'ok'));
/* 退给助手的说明里带着工具与参数的名称，含有这类名称的句子不显示给作者；引号里的内容、路径与文件名不算 */
const NAMED = /“[^”]*”|(?<!\w)(?:~|[A-Z]:|Mods)?[\/\\][^\s“”，。；]+|[\w-]+\.(?:json|png|jpe?g|webp|bmp|gif|mp3|wav|ogg|flac|m4a|mp4|webm|mov|mkv|txt|md|csv|docx?)\b/gi, plainly = t => t.split(/(?<=[。；\n])/).filter(s => !/[a-z]{2,}/.test(s.replace(NAMED, ''))).join('').trim();
function told(x) {
  if (retold(x)) return (/"code": "not_agreed"/.test(x.result || '') ? '剧情尚未确认，没有写入内容。' : FIRST.test(x.result || '') ? '已先向助手提供所需资料，由助手核对后重新提交。' : '内容不完整或格式有误，已退回助手补正。') + (S.items.slice(S.items.indexOf(x) + 1).some(y => y.k === 'tool' && y.name === x.name && y.status === 'ok') ? '随后已提交成功。' : '');
  const bad = /^\{"error": "((?:[^"\\]|\\.)*)/.exec(x.result || ''); if (bad) { try { return plainly(window.STUDIO_WORDS(JSON.parse('"' + bad[1] + '"').split('\n\n')[0], '未能完成。')) || '未能完成。'; } catch { return '未能完成。'; } }
  if (x.name === 'direct_event' && x.status === 'ok') { const list = k => { try { return JSON.parse(new RegExp(`"${k}":\\s*(\\[(?:\\s*"(?:[^"\\\\]|\\\\.)*",?)*\\s*\\])`).exec(x.result)[1]); } catch { return []; } }, done = list('done'), left = list('left'), unmet = list('unmet'); return [...(done.length || unmet.length ? done : ['画面与文字相符，没有改动。']), ...(unmet.length ? ['提出的调整都没有执行。', ...unmet] : []), ...(left.length ? ['', '仍需留意：', ...left] : [])].join('\n'); }
  if (x.work?.length) return x.work.slice(0, 40).map(w => `${VERB[w.verb]}${T(w.table)}：${w.name || '未命名'}${w.verb === 'edit' ? (v => v.length ? `（${v.join('、')}）` : '')(w.fields.map(f => w.labels?.[f]).filter(Boolean)) : ''}${typeof w.was?.content === 'string' && w.was.content ? `\n　原文：${D.strip(w.was.content)}` : ''}`).join('\n') + (x.work.length > 40 ? `\n共 ${x.work.length} 项` : '');
  return x.status === 'run' ? '正在处理。' : x.status === 'bad' ? '未能完成。' : '已完成。';
}
/* 思考和操作连在一起算一段过程：进行中露出最近几项，结束后收成一行 */
const STEP = new Set(['tool', 'think']);
function ops(set, k) {
  const open = S.grown.has('o' + k), live = S.running && k + set.length === S.items.length, tools = set.filter(x => x.k === 'tool'), wrote = tools.filter(x => x.status === 'ok' && /^(create|add|edit|set|delete|update|save|write|import|organize|adopt|undo|direct)/.test(x.name)).length;
  const row = x => { const n = S.items.indexOf(x); if (x.k === 'think') return live && !open && n !== S.items.length - 1 ? '' : one(x, n); const [icon, label, at, note] = op(x), more = S.grown.has('t' + n), soft = retold(x); return `<div class="ai-op ${soft ? 'again' : x.status}"><button type="button" data-a="grow" data-k="t${n}">${x.status === 'run' ? '<i class="spinner"></i>' : ico(x.status === 'bad' && !soft ? 'warn' : icon)}<span>${esc(label)}</span>${note ? `<code>${esc(String(note).slice(0, 80))}</code>` : ''}${x.work?.length ? `<small class="ai-n">${tally(x.work)}</small>` : ''}</button>${/^\d+$/.test(at?.[1] ?? '') && x.status === 'ok' ? `<button type="button" class="icon-button bare" data-a="go" data-table="${esc(at[0])}" data-id="${esc(at[1])}" aria-label="打开" data-tip="打开">${ico('jump')}</button>` : ''}${more ? `<pre>${esc(x.ours ? told(x) : [given(x.input), x.result && (x.status === 'bad' ? window.STUDIO_WORDS(x.result, '未能完成。') : REMARK.test(x.name) ? '' : x.result.slice(0, 3000)) || (x.status === 'run' ? '正在处理。' : x.status === 'bad' ? '未能完成。' : '')].filter(Boolean).join('\n\n') || '已完成。')}</pre>` : ''}</div>`; };
  const head = `<button type="button" class="ai-more${open ? ' on' : ''}" data-a="grow" data-k="o${k}">${ico('down')}<span>${tools.length ? `${live ? '正在处理，' : ''}已完成 ${tools.filter(x => x.status !== 'run').length} 项操作${wrote ? `，其中 ${wrote} 项为修改` : ''}` : live ? '正在思考' : '思考过程'}</span></button>`;
  return `<div class="ai-ops">${set.length > 1 || !tools.length ? head : ''}${(open || set.length === 1 && tools.length ? set : live ? set.slice(-4) : []).map(row).join('')}</div>`;
}
function body() {
  if (!S.items.length) return welcome(); let html = '', k = 0;
  while (k < S.items.length) { if (inside(S.items[k])) k++; else if (STEP.has(S.items[k].k)) { let e = k; while (STEP.has(S.items[e]?.k) && !inside(S.items[e])) e++; html += `<section data-key="o${k}">${ops(S.items.slice(k, e), k)}</section>`; k = e; } else { html += `<section data-key="i${k}">${one(S.items[k], k)}</section>`; k++; } }
  const last = S.items.at(-1); if (S.running && !writes() && !['think', 'ask'].includes(last.k) && !(last.k === 'tool' && last.status === 'run')) html += '<section data-key="wait" class="ai-wait"><i></i><i></i><i></i></section>'; return html;
}

/* ── 空白时 ── 按当前页面给出几条现成的用法 */
const IDEAS = {
  story: [['编排当前事件的演出', '对照画面重新编排当前事件的演出：站位、朝向、表情与动作，并补全缺少的背景、音效和背景音乐。'], ['续写后续事件', '根据当前事件的内容续写一个后续事件，承接其中的选择，并设置好触发条件与奖励。'], ['检查剧情线的衔接', '检查本模组各事件之间的先后关系与条件，找出无法触发或前后矛盾的地方并修正。'], ['改编一段原版剧情', '查找一段与当前人物相关的原版剧情，说明改编方向，再按合适方案加入本模组。']],
  persons: [['创建一位新人物', '创建一位可社交的新人物，包括介绍、性格、成长、喜好与企鹅空间，并生成立绘和常用表情。'], ['为当前人物生成表情', '为当前人物生成一套常用表情的立绘，并配置到对应位置。'], ['设计人物剧情线', '为当前人物设计一条从相识到至交的剧情线，先列出大纲。']],
  messages: [['编写一段短信', '为当前人物编写一段有选项分支的短信，并设置发送条件。']], space: [['编写企鹅动态', '为多位人物各编写一条符合年代与性格的企鹅动态，包含评论与回复。']],
  items: [['设计一组物品', '设计三件符合年代的物品，填写效果、售价与上架时间，并生成图标。']], images: [['生成背景', '生成一张背景：'], ['生成 CG', '生成一张 CG：']], audio: [['制作背景音乐', '制作一段适合的背景音乐：']],
  home: [['从一个想法开始', '根据下面的想法规划并制作一段完整剧情：'], ['检查本模组', '全面检查本模组，修正能确定的问题，其余列出说明。'], ['了解本模组', '概括本模组的人物、剧情线与完成情况。']],
};
function welcome() {
  const p = pid(), links = S.links.filter(l => l.status === 'ready'), wait = S.links.some(l => l.status === 'wait'), list = IDEAS[here()] || IDEAS.home;
  if (!S.ready) return '<div class="ai-hi"><i class="spinner"></i></div>'; if (!links.length) return `<div class="ai-hi">${ico('spark')}<h3>${wait ? '正在查找 AI 工具' : '连接 AI 工具'}</h3><p>${wait ? '首次查找需要数秒。' : '支持 Codex、Claude Code、Antigravity、DeepSeek Harness、Gemini CLI 等工具，也可填写模型接口。'}</p>${S.links.filter(l => !['ready', 'wait'].includes(l.status)).map(l => `<button type="button" data-a="login" data-id="${l.id}"><strong>${esc(l.name)}</strong><small>${l.status === 'login' ? '尚未登录' : esc(window.STUDIO_WORDS(l.message, '连接失败'))}</small></button>`).join('')}${wait ? '<i class="spinner"></i>' : '<div class="row"><button type="button" data-a="again">重新查找</button><button type="button" class="primary" data-a="settings">添加连接</button></div>'}</div>`;
  return `<div class="ai-hi">${ico('spark')}<h3>AI 助手</h3><p>${p ? '可编写剧情、设置演出与效果、制作素材，修改后可一键撤回。' : '请先打开一个模组。'}</p>${p ? list.map(([l, t]) => `<button type="button" data-a="idea" data-v="${esc(t)}"><strong>${esc(l)}</strong></button>`).join('') + '<button type="button" class="quiet" data-a="guide">操作引导</button>' : ''}</div>`;
}

/* ── 当前位置 ── 正在看的内容随消息一起交给助手，可以逐条去掉 */
const stage = () => window.STUDIO_WORKSHOP_NAV?.isOpen?.() === false && !!window.STUDIO_DOC?.S?.doc, here = () => stage() ? 'story' : window.DeskHost?.feature || 'home';
function context() {
  if (!pid()) return { items: [] }; const out = { items: [] }, sec = M.sectionOf(here()); out.page = (sec ? sec.label + ' › ' : '') + (stage() ? '剧本' : M.label(here()));
  if (stage()) { const A = window.STUDIO_DOC, e = A.S.doc.events?.[A.S.event], t = A.S.doc.talks?.[A.S.selected]; if (e) out.items.push({ table: 'EvtCfg', id: e.id, name: D.strip(e.title) || '未命名事件', label: '事件' }); if (t) { let text = ''; try { text = A.talkText(t); } catch { /* 正文还没读入 */ } out.line = `${t.id} ${A.speaker(t)}：${String(text).slice(0, 90)}`; } }
  else { const P = window.DeskHost?.page, table = P?.def?.table, many = here() === 'story' && P.ui?.view !== 'plan' && P.ui?.pick?.length > 1 ? P.ui.pick : null; if (P?.s && table && P.id) for (const id of many || [P.id]) { const r = P.s.get(table, id); if (r) out.items.push({ table, id: Number(id), name: P.title ? P.title(r) : D.strip(D.nameOf(r)), label: P.def.list?.unit || T(table) }); } }
  out.items = out.items.slice(0, 12); const bad = (D.troubles || []).filter(x => Date.now() - x.at < 6e5).slice(-3); if (bad.length) out.errors = bad.map(x => x.text); return out;
}
const chips = () => { const c = context(); return [...c.items.map(x => [x.table + x.id, x.label + ' · ' + x.name]), ...(c.line ? [['line' + c.line.split(' ')[0], '选中的对话']] : [])].filter(([k]) => !S.off.has(k)); };

/* ── 模型 ── 名称前标出来自哪个工具 */
const linkOf = id => S.links.find(l => l.id === id), modelOf = (l, id) => l?.models?.find(m => m.id === id) || l?.models?.find(m => m.default) || l?.models?.[0];
function choose() {
  // 新对话里已经选好的模型不因后台刷新而变
  const last = S.settings.last || {}, s = S.sessions.find(x => x.id === S.sid); if (!s && pick.mine && linkOf(pick.link)?.status === 'ready') return; const from = s || last; let l = linkOf(from.link); if (!l || l.status !== 'ready' && !s) l = S.links.find(x => x.status === 'ready') || l; pick = { link: l?.id || null, model: from.link === l?.id ? from.model : null, effort: from.link === l?.id ? from.effort : null }; mode = s?.mode || S.settings.mode || 'auto'; work = s?.work || S.settings.work || 'story';
}
const WAY = { story: ['剧情', '剧情模式：先确认方案或大纲，再编写'], edit: ['编辑', '编辑模式：按要求直接修改'] };
const EFFORT = { none: '无', off: '关闭', minimal: '最低', low: '低', medium: '中', high: '高', xhigh: '更高', max: '最高', ultra: '极限', persistent: '持续', auto: '自动', default: '默认', on: '开启', adaptive: '自适应', dynamic: '自适应' }, strength = (m, v) => EFFORT[v] || (m?.efforts?.includes(v) ? `第 ${m.efforts.indexOf(v) + 1} 档` : ''), MODE = { auto: ['直接修改', '自动完成修改，结束后可一键撤回'], ask: ['修改前确认', '每项修改先显示内容，确认后执行'], read: ['仅讨论', '只查看和提供建议，不修改模组'] };
function models(at) {
  const html = () => { const l = linkOf(pick.link), m = modelOf(l, pick.model), effort = pick.effort || m?.effort, ro = !!project()?.readOnly; const fuel_ = gauge(pick.link); return `<div class="ai-mf" data-key="fuel" style="flex:none" ${fuel_ ? '' : 'hidden'}>${fuel_}</div><div class="ai-ms" data-key="list" style="min-height:96px">${S.links.map(x => `<section><h4>${esc(x.name)}<small>${(tank[x.id]?.rows || []).slice(0, 2).map(r => `${esc(r.name)} ${r.left !== undefined ? r.left + '%' : esc(r.text)}`).join('　')}</small></h4>${x.status === 'ready' ? x.models.map(v => `<button type="button" data-m="${esc(x.id)}" data-v="${esc(v.id)}" class="${pick.link === x.id && m?.id === v.id ? 'on' : ''}"><em>${esc(x.name)}</em><span>${esc(v.name)}</span>${v.resolved ? `<small>${esc(v.resolved.replace(/^claude-/, ''))}</small>` : ''}</button>`).join('') : x.status === 'login' ? `<button type="button" data-in="${esc(x.id)}">${ico('lock')}<span>尚未登录，点击登录</span></button>` : `<p>${x.status === 'wait' ? '正在读取模型' : esc(window.STUDIO_WORDS(x.message, '连接失败'))}</p>`}</section>`).join('') || '<p class="note">尚未找到 AI 工具</p>'}</div><footer class="ai-mf" data-key="foot" style="flex:none">${m?.efforts?.length ? `<div><span>思考强度</span><span class="seg wrap">${m.efforts.map(v => `<button type="button" data-e="${esc(v)}" aria-pressed="${v === effort}">${strength(m, v)}</button>`).join('')}</span></div>` : ''}<div><span>修改方式</span><span class="seg wrap">${Object.entries(MODE).map(([v, [t, n]]) => `<button type="button" data-o="${v}" data-tip="${n}" aria-pressed="${v === mode}" ${ro ? 'disabled' : ''}>${t}</button>`).join('')}</span></div><div class="row"><button type="button" class="quiet" data-x="again">${ico('refresh')}重新查找</button><button type="button" class="quiet" data-x="settings">${ico('gear')}管理连接</button></div></footer>`; };
  D.pop(at, html(), { cls: 'ai-pop', side: 'top', width: 340, setup(node, close) {
    const box = node.getBoundingClientRect(); Object.assign(node.style, { display: 'flex', flexDirection: 'column', top: 'auto', bottom: innerHeight - box.bottom + 'px', maxHeight: box.bottom - 8 + 'px' });   // 下沿不动，内容增加时向上长
    const again = () => { if (node.isConnected) morph(node, html()); else removeEventListener('desk-ai-fuel', again); }; addEventListener('desk-ai-fuel', again); for (const l of S.links) if (l.status === 'ready') fuel(l.id); node.querySelector('.on')?.scrollIntoView({ block: 'center' });
    node.onclick = async e => { const b = e.target.closest('button'); if (!b || b.disabled) return; const s = b.dataset, was = [{ ...pick }, mode]; try {
      if (s.m) { pick = { mine: true, link: s.m, model: s.v, effort: pick.link === s.m && modelOf(linkOf(s.m), s.v)?.efforts?.includes(pick.effort) ? pick.effort : null }; again(); await change({ link: s.m, model: s.v, effort: pick.effort }); } else if (s.e) { pick.effort = s.e; pick.mine = true; again(); await change({ effort: s.e }); } else if (s.o) { mode = s.o; again(); if (S.sid) await change({ mode }); else take(await api('/settings', { mode, project: pid() })); foot(); } else if (s.in) { close(); login(s.in); } else if (s.x === 'again') { close(); look(true); } else if (s.x === 'settings') { close(); settings(); }
    } catch (x) { if (s.m || s.e || s.o) { [pick, mode] = was; again(); foot(); } fail(x); } };
  } });
}
const change = async v => { if (S.sid) { const r = await api('/session', { action: 'change', id: S.sid, project: pid(), ...v }); take(r); } foot(); };
const settings = () => window.STUDIO_OPEN_SETTINGS?.('ai'), guide = async () => { await D.need('guide'); return window.DeskGuide.start('ai'); };
async function login(id) { await api('/login', { id }); toast('已打开登录窗口，完成登录后点击“重新查找”。'); }

/* ── 画 ── */
const MIC = `<button type="button" class="icon-button bare ai-mic" data-mic aria-label="语音输入" data-tip="按住说话，点击进入连续对话（${D.key('Ctrl+Shift+空格')}）" data-tip-side="top">${ico('mic')}</button>`;
const btn = (a, icon, tip) => `<button type="button" class="icon-button bare" data-a="${a}" aria-label="${tip}" data-tip="${tip}">${ico(icon)}</button>`;
function shell() {
  root = document.createElement('aside'); root.id = 'desk-ai'; root.className = 'w'; root.hidden = true; root.setAttribute('aria-label', 'AI 助手');
  root.innerHTML = `<header class="w-hd ai-hd"><button type="button" class="ai-title" data-a="list" aria-haspopup="menu"><strong></strong>${ico('down')}</button><span class="sp"></span>${btn('new', 'plus', '新对话')}${btn('mini', 'minus', '折叠为一条')}${btn('page', 'expand', '放大')}${btn('close', 'x', '关闭')}</header><div class="ai-mini"><i class="ai-orb"></i><button type="button" data-a="float" class="ai-now"></button>${MIC}${btn('float', 'up', '展开')}${btn('close', 'x', '关闭')}</div><nav class="ai-side" aria-label="历史对话"></nav><div class="ai-list" role="log"></div><section class="ai-work" aria-label="工作画面"></section><button type="button" class="ai-down" data-a="bottom" aria-label="回到最新" hidden>${ico('down')}</button><form class="ai-in"><div class="ai-ctx"></div><div class="ai-hear" hidden><i class="ai-bars"><b></b><b></b><b></b><b></b><b></b></i><p></p><small></small></div><textarea rows="1" placeholder="描述需求，可粘贴或拖入文件" aria-label="给 AI 助手的消息"></textarea><div class="ai-bar"></div><input type="file" multiple hidden></form>${['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw'].map(e => `<i class="ai-rs" data-e="${e}" aria-hidden="true"></i>`).join('')}`;
  document.body.append(root); root.addEventListener('click', click); const box = root.querySelector('textarea'), form = root.querySelector('.ai-in'), file = root.querySelector('input[type=file]'), list = root.querySelector('.ai-list');
  S.text = S.kept = box.value = sessionStorage['studio-ai-text'] || ''; requestAnimationFrame(() => grow(box));
  box.addEventListener('input', () => { S.text = box.value; S.next = false; grow(box); foot(true); }); box.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (S.running && S.sid && S.text.trim()) next(); else send(); } if (e.key === 'Escape') box.blur(); });
  box.addEventListener('paste', e => { const f = [...(e.clipboardData?.files || [])]; if (f.length) { e.preventDefault(); attach(f); } }); form.addEventListener('submit', e => { e.preventDefault(); send(); }); file.onchange = () => { attach([...file.files]); file.value = ''; };
  root.addEventListener('submit', e => { const f = e.target.closest('.ai-ask form'); if (!f) return; e.preventDefault(); const v = f.querySelector('input').value.trim(), i = S.items.find(x => x.id === f.dataset.ask); if (!v) return; if ('late' in f.dataset) return void later(i, v).catch(fail); decide(i, v).then(() => reply(f.dataset.ask, v)).catch(fail); });
  root.addEventListener('dragover', e => { if ([...e.dataTransfer.types].includes('Files')) { e.preventDefault(); root.classList.add('over'); } }); root.addEventListener('dragleave', e => { if (!root.contains(e.relatedTarget)) root.classList.remove('over'); }); root.addEventListener('drop', e => { root.classList.remove('over'); if (e.dataTransfer.files.length) { e.preventDefault(); e.stopPropagation(); attach([...e.dataTransfer.files]); } });
  list.addEventListener('scroll', () => { stick = near(list); root.querySelector('.ai-down').hidden = stick; }, { passive: true });
  root.addEventListener('pointerdown', grab); root.querySelector('.ai-hd').addEventListener('dblclick', e => { if (!e.target.closest('button')) turn(shape === 'page' ? 'float' : 'page'); });
}
/* 现成的话填进输入框：已经写了一半的草稿留着，接在后面；只有上一次填的原样未动时才换掉 */
const fill = text => { const box = root.querySelector('textarea'), old = S.text; S.text = S.filled = box.value = old.trim() && old !== S.filled ? old.trimEnd() + '\n' + text : text; grow(box); return box; };
const grow = n => { n.style.height = 'auto'; n.style.height = Math.min(220, n.scrollHeight) + 'px'; };

/* ── 窗的位置 ── 抓着标题栏拖到哪儿停在哪儿，四边能拉大小。位置按离哪条边近来记，主窗口变大变小以后仍在原处 */
let shape = 'float'; const EDGE = 10, clamp = (v, a, b) => Math.min(Math.max(v, a), Math.max(a, b));
const kept = () => ({ w: 396, h: 0, ax: 'r', dx: 24, ay: 'b', dy: 48, ...D.state.get('ai-win', {}) });
function seat() {
  if (!root) return; root.dataset.shape = shape; for (const k of ['aria-label', 'data-tip']) root.querySelector('.ai-hd [data-a=page]').setAttribute(k, shape === 'page' ? '还原为小窗' : '放大'); document.body.toggleAttribute('data-ai-page', S.open && shape === 'page'); if (shape === 'page') return root.removeAttribute('style');
  const p = kept(), W = innerWidth, H = innerHeight, mini = shape === 'mini', w = mini ? clamp(p.w, 280, 340) : clamp(p.w, 320, W - 2 * EDGE), h = mini ? 46 : clamp(p.h || Math.min(600, Math.round(H * .6)), 260, H - 2 * EDGE);
  put(p.ax === 'r' ? W - p.dx - w : p.dx, p.ay === 'b' ? H - p.dy - h : p.dy, w, h);
}
const put = (x, y, w, h) => Object.assign(root.style, { left: clamp(x, EDGE, innerWidth - w - EDGE) + 'px', top: clamp(y, EDGE, innerHeight - h - EDGE) + 'px', width: w + 'px', height: h + 'px' });
const keepSeat = sized => { const r = root.getBoundingClientRect(), W = innerWidth, H = innerHeight, right = W - r.right < r.left, low = H - r.bottom < r.top; D.state.set('ai-win', { ...kept(), ...(sized ? { w: Math.round(r.width), h: Math.round(r.height) } : {}), ax: right ? 'r' : 'l', dx: Math.round(right ? W - r.right : r.left), ay: low ? 'b' : 't', dy: Math.round(low ? H - r.bottom : r.top) }); };
function grab(e) {
  if (e.button || shape === 'page') return; const edge = e.target.closest('.ai-rs')?.dataset.e; if (!edge && (!e.target.closest('.ai-hd,.ai-mini') || e.target.closest('.icon-button'))) return;
  const r = root.getBoundingClientRect(), x = e.clientX, y = e.clientY; let moved = !!edge; if (edge) e.preventDefault();
  const move = ev => {
    const dx = ev.clientX - x, dy = ev.clientY - y; if (!moved && Math.hypot(dx, dy) < 5) return; if (!moved) { moved = true; root.classList.add('moving'); getSelection()?.removeAllRanges(); }
    if (!edge) { const snap = (v, max) => v < EDGE + 9 ? EDGE : v > max - 9 ? max : v; return put(snap(r.left + dx, innerWidth - r.width - EDGE), snap(r.top + dy, innerHeight - r.height - EDGE), r.width, r.height); }
    let { left, top, right, bottom } = r; if (edge.includes('e')) right = clamp(right + dx, left + 320, innerWidth - EDGE); if (edge.includes('w')) left = clamp(left + dx, EDGE, right - 320); if (edge.includes('s')) bottom = clamp(bottom + dy, top + 260, innerHeight - EDGE); if (edge.includes('n')) top = clamp(top + dy, EDGE, bottom - 260);
    put(left, top, right - left, bottom - top); if (stick) { const l = root.querySelector('.ai-list'); l.scrollTop = low(l); }
  };
  const up = ev => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); removeEventListener('pointercancel', up); root.classList.remove('moving'); if (!moved) return; keepSeat(!!edge); if (ev.type === 'pointerup') { const eat = c => { c.stopPropagation(); c.preventDefault(); }; addEventListener('click', eat, { capture: true, once: true }); setTimeout(() => removeEventListener('click', eat, true), 60); } };
  addEventListener('pointermove', move); addEventListener('pointerup', up); addEventListener('pointercancel', up);
}
/* 小窗、一条、整页之间切换 */
function turn(to) {
  if (to === shape) return Promise.resolve();
  return D.swap(() => { const was = shape; shape = to; if (was === 'page' && to !== 'page') window.DeskWork?.leave(); if (to !== 'page') D.state.set('ai-shape', to); seat(); draw(); foot(); }, { morph: () => root }).then(() => { if (to !== 'mini' && S.open) root.querySelector('textarea').focus({ preventScroll: true }); });
}
/* 打开从下方浮上来，关闭淡出以后才收走 */
function rise(on) {
  for (const a of root.getAnimations()) if (a.id === 'rise') a.cancel(); if (on) root.hidden = false; if (D.calm()) { root.hidden = !on; return; } const low = { opacity: 0, transform: 'translateY(14px)' }, set = { opacity: 1, transform: 'none' };
  const a = root.animate(on ? [low, set] : [set, low], { duration: on ? 200 : 130, easing: on ? 'cubic-bezier(.22,.8,.24,1)' : 'ease-in', id: 'rise', fill: on ? 'none' : 'forwards' }); if (!on) a.onfinish = () => { if (!S.open) root.hidden = true; a.cancel(); };
}
/* 跟在最新一条后面；等着答复的方案比窗口高时，第一次显示停在它的开头，之后停在哪里由作者决定 */
let begun = '';
const low = list => { if (!S.items.length) return 0; const end = list.scrollHeight - list.clientHeight, last = list.lastElementChild, key = S.sid + last?.dataset.key; if (begun === key || !last?.querySelector('.ai-pp:not(.off)')) return end; begun = key; return Math.min(end, last.offsetTop - list.offsetTop - 10); };
let stick = true, queued = false, drawn = '', gliding = 0; const near = list => performance.now() < gliding || list.scrollHeight - list.scrollTop - list.clientHeight < 60;
/* 末尾多出或少去一整块时，其余内容滑到新的位置；逐字增加的回复与刚打开的对话直接显示 */
function glide(list, by) {
  const now = [S.sid, shape, list.clientWidth, list.clientHeight].join(), same = now === drawn; drawn = now; if (!same || Math.abs(by) < 60 || Math.abs(by) > list.clientHeight || D.calm()) return;
  gliding = performance.now() + 280; for (const n of [...list.children].slice(-8)) n.animate([{ transform: `translateY(${by}px)` }, { transform: 'none' }], { duration: 260, easing: 'cubic-bezier(.22,.8,.24,1)' });
}
function draw() {
  if (queued || !S.open) return; queued = true; requestAnimationFrame(() => {
    queued = false; const run = S.running || S.sessions.some(s => s.running); root.classList.toggle('busy', run); if (shape === 'mini') { root.querySelector('.ai-now').textContent = hearing() || doing(); return; }
    if (shape === 'page') { side(); const w = root.querySelector('.ai-work'); if (!w.firstChild) window.DeskWork.mount(w, S, { project, op: i => S.running ? ['', doing()] : op(i), call: p => api(p), open: (t, id) => { turn('float'); window.DeskShell.openRecord(t, String(id), ''); } }); else window.DeskWork.update(); } else if (root.querySelector('.ai-work').firstChild) root.querySelector('.ai-work').replaceChildren();
    const list = root.querySelector('.ai-list'), before = track(list), from = list.scrollTop; morph(list, body()); track(list, before); root.querySelector('.ai-title strong').textContent = S.sessions.find(s => s.id === S.sid)?.title || 'AI 助手'; if (stick) { list.scrollTop = low(list); glide(list, list.scrollTop - from); } stick = near(list); root.querySelector('.ai-down').hidden = stick; plant();
  });
}
/* 章节多时，列表在卡片里滚动：正在编写的一章与它的下一章始终露着，看不到时才移动。作者滚到别处，或正在阅读展开的正文时，不跟随 */
function track(list, was) {
  const box = list.querySelector('.ai-wr.live>ol'); if (!box) return null; const row = box.querySelector('.on'), high = box.clientHeight, top = row?.offsetTop, end = top + row?.offsetHeight, from = box.scrollTop;
  if (was === undefined) return { box, seen: !row || top < from + high && end > from }; const first = was?.box !== box; if (!row || row.dataset.key === box.dataset.liveRow || !first && !was.seen || box.querySelector('.ai-tx')) return null;
  box.dataset.liveRow = row.dataset.key; if (top < from || Math.min(end + 46, box.scrollHeight) > from + high) box.scrollTo({ top: (top + end - high) / 2, behavior: first || D.calm() ? 'auto' : 'smooth' });
}
/* 展开的正文从这一章的开头读起 */
const reveal = row => { const box = row.parentNode; if (row.offsetTop + row.offsetHeight > box.scrollTop + box.clientHeight) box.scrollTo({ top: row.offsetTop, behavior: D.calm() ? 'auto' : 'smooth' }); };
/* 对话属于哪个模组。文件夹改名或移动后模组的编号会变，按名称认回来；模组已不在时为空 */
let listed = null, ids = new Map(), names = new Map();
const home = s => {
  if (!s.project || s.project === pid()) return pid(); const all = window.STUDIO_PROJECTS?.() || []; if (!all.length) return s.project;
  if (listed !== all) { listed = all; ids = new Map(all.map(p => [p.id, p.name])); names = new Map(all.filter(p => !p.readOnly).map(p => [p.name, p.id])); } return ids.has(s.project) ? s.project : names.get(s.projectName) || null;
};
const orphan = () => { const s = S.sid && S.sessions.find(x => x.id === S.sid); return !!s && !home(s); };
const modOf = s => ids.get(home(s)) || s.projectName || '未命名模组';
const past = () => { const own = [], rest = []; for (const s of S.sessions) (home(s) === pid() ? own : rest).push(s); return [own, rest]; };
/* 整页左侧：当前模组的历史对话按日期分组，其他模组的排在后面；底下是当前工具的剩余额度 */
const day = t => { const d = new Date(t * (t < 1e12 ? 1000 : 1)), n = new Date(), gap = Math.floor((new Date(n.getFullYear(), n.getMonth(), n.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5); return gap <= 0 ? '今天' : gap === 1 ? '昨天' : gap < 7 ? '本周' : `${d.getMonth() + 1} 月`; };
function side() {
  const row = (s, note) => `<button type="button" data-a="open" data-id="${esc(s.id)}" data-key="${esc(s.id)}" class="${s.id === S.sid ? 'on' : ''}">${s.running ? '<i class="spinner"></i>' : ''}<span>${esc(s.title || '新对话')}</span><small>${esc(note)}</small></button>`, [own, rest] = past(); let g = '';
  const list = own.map(s => { const k = day(s.updated || s.created || 0); return (k === g ? '' : `<h4>${g = k}</h4>`) + row(s, linkOf(s.link)?.name || ''); }).join('') + (rest.length ? '<h4>其他模组</h4>' + rest.map(s => row(s, modOf(s))).join('') : '');
  morph(root.querySelector('.ai-side'), `<button type="button" class="primary" data-a="new">${ico('plus')}新对话</button><div class="ai-ses">${list || (S.ready ? `<div class="ai-none"><i></i>${ico('chat')}<p>暂无历史对话</p></div>` : '')}</div>${gauge(pick.link)}`); fuel(pick.link);
}
/* ── 剩余额度 ── 各工具自己报的数；报不了的不显示 */
const tank = {};
async function fuel(id, fresh = false) { if (!id || tank[id]?.busy || !fresh && tank[id] && Date.now() - tank[id].at < 9e4) return; tank[id] = { ...tank[id], busy: true, at: Date.now() }; try { const r = await api('/quota?' + new URLSearchParams({ link: id, ...(fresh ? { fresh: 1 } : {}) })); tank[id] = { rows: r.rows, at: Date.now() }; } catch { tank[id] = { rows: tank[id]?.rows || [], at: Date.now() }; } if (shape === 'page') side(); foot(true); dispatchEvent(new CustomEvent('desk-ai-fuel')); }
const until = t => { const m = Math.round((t * 1000 - Date.now()) / 6e4); return m <= 0 ? '即将重置' : m < 60 ? m + ' 分钟后重置' : m < 2880 ? Math.round(m / 60) + ' 小时后重置' : Math.round(m / 1440) + ' 天后重置'; };
const gauge = id => { const rows = tank[id]?.rows; return rows?.length ? `<div class="ai-fuel"><h4>剩余额度<small>${esc(linkOf(id)?.name || '')}</small></h4>${rows.map(r => `<div class="${r.left !== undefined && r.left < 15 ? 'low' : ''}"><span>${esc(r.name)}</span><b class="num">${r.left !== undefined ? r.left + '%' : esc(r.text)}</b>${r.left !== undefined ? `<i style="--v:${r.left}%"></i>` : ''}${r.resets ? `<small>${until(r.resets)}</small>` : ''}</div>`).join('')}</div>` : ''; };
const least = id => { const v = (tank[id]?.rows || []).map(r => r.left).filter(v => v !== undefined); return v.length ? Math.min(...v) : null; };
/* 收成一条时显示的那句：正在做的事，或最近一次的结果 */
function doing() { const run = writes(), last = S.items.findLast(x => !inside(x)), r = run && current(run); if (last?.k === 'ask' && !('answer' in last)) return '等待确认'; if (r) return `编写第 ${r.n} 章${inTurn(run) ? `，共 ${run.rows.length} 章` : ''}`; if (!S.running && last?.k === 'write') return far(last); if (!S.running) { const c = S.items.findLast(i => i.k === 'changes' && !i.undone); return c ? `本轮修改 ${c.rows.length} 项` : 'AI 助手'; } const t = S.items.findLast(i => i.k === 'tool'); return t ? op(t)[1] : '正在思考'; }
function foot(light = false) {
  if (!root) return; if (S.kept !== S.text) sessionStorage['studio-ai-text'] = S.kept = S.text; const l = linkOf(pick.link), m = modelOf(l, pick.model), bar = root.querySelector('.ai-bar'), ctx = root.querySelector('.ai-ctx'), locked = !!project()?.readOnly, gone = orphan(), can = !!pid() && !!l && !gone && (S.text.trim() || S.files.length) && !S.files.some(f => f.busy);
  if (!light) morph(ctx, `<span class="seg ai-way" role="group" aria-label="工作方式">${Object.entries(WAY).map(([k, [l, tip]]) => `<button type="button" data-a="way" data-v="${k}" aria-pressed="${work === k}" data-tip="${tip}" data-tip-side="top">${l}</button>`).join('')}</span>` + chips().map(([k, t]) => `<span class="ai-chip" data-key="${esc(k)}"><b>${esc(t)}</b><button type="button" data-a="off" data-k="${esc(k)}" aria-label="不附带">${ico('x')}</button></span>`).join('') + S.files.map((f, i) => `<span class="ai-chip file" data-key="f${f.key}">${f.url ? `<img src="${f.url}" alt="">` : ico('clip')}<b>${esc(f.name)}</b><small>${f.busy ? '正在添加' : size(f.size)}</small><button type="button" data-a="unfile" data-i="${i}" aria-label="移除">${ico('x')}</button></span>`).join(''));
  const effort = pick.effort || m?.effort, used = S.usage?.window ? Math.round(S.usage.used / S.usage.window * 100) : 0, rest = least(pick.link);
  morph(bar, `<button type="button" class="icon-button bare" data-a="file" aria-label="添加附件" data-tip="添加附件">${ico('clip')}</button><button type="button" class="ai-pick" data-a="models" aria-haspopup="dialog" data-tip="模型、思考强度与修改方式" data-tip-side="top">${l ? `<em>${esc(l.name)}</em><span>${esc(m?.name || '默认模型')}</span>${m?.efforts?.length ? `<small>${strength(m, effort)}</small>` : ''}` : '<span>选择模型</span>'}${ico('down')}</button>${gone ? '<small class="hot">所属模组已不存在，仅供查看</small>' : locked ? '<small>只读模组</small>' : mode !== 'auto' ? `<small class="hot">${MODE[mode][0]}</small>` : ''}<span class="sp"></span>${used > 60 ? `<small class="num" data-tip="对话长度占模型上限的比例">${used}%</small>` : ''}${rest !== null && rest < 25 ? `<small class="num low" data-tip="当前工具的剩余额度">剩余 ${rest}%</small>` : ''}${MIC}${S.running ? `<button type="button" class="ai-go stop" data-a="stop" aria-label="停止" data-tip="停止">${ico('stop')}</button>` : `<button type="submit" class="ai-go primary" ${can ? '' : 'disabled'} aria-label="发送" data-tip="发送">${ico('up')}</button>`}`);
}

/* ── 语音 ── 说的话边听边显示；识别完直接发送，正在处理时排在后面 */
const hearing = () => { const v = window.DeskVoice?.now; return !v ? '' : v.state === 'open' ? '正在准备麦克风' : [v.wait, v.text].filter(Boolean).join('，') || (v.state === 'end' ? '正在识别' : v.live === false ? '正在聆听，说完后显示文字' : '正在聆听'); };
function hear() { if (!root) return; const v = window.DeskVoice?.now, box = root.querySelector('.ai-hear'); root.classList.toggle('hearing', !!v); box.hidden = !v; if (v) { box.querySelector('p').textContent = hearing(); box.querySelector('small').textContent = v.state === 'end' ? '' : v.free ? '停顿后发送，再次点击麦克风结束' : '松开后发送，按 Esc 取消'; } if (shape === 'mini') root.querySelector('.ai-now').textContent = hearing() || doing(); }
addEventListener('desk-voice', hear);
async function heard(text, { clip } = {}) {
  const box = root.querySelector('textarea'), old = S.text.trim(); if (clip) S.files.push({ ...clip, key: clip.id, url: '' }); if (text) { S.text = box.value = old ? old + (/[，。！？,.!?]$/.test(old) ? '' : '，') + text : text; grow(box); } S.spoken = true; foot();
  if (S.settings.voice?.send === false) return; if (writes()) return next(); if (S.running) { S.next = true; return; } return send();
}
/* 正在回复时发送的消息排在后面；正在按大纲编写时先停下来，写成的内容都保留 */
const next = () => { S.next = true; if (!writes()) return void toast('当前回复结束后发送。', 'note'); toast('编写已停止，消息随后发送。', 'note'); return stop(); };
const stop = async () => { S.ending = true; draw(); try { await api('/stop', { id: S.sid }); } catch (e) { S.ending = false; draw(); fail(e); } }, halt = () => { S.next = false; if (S.sid && S.running) return stop(); };

/* ── 操作 ── */
async function attach(list) {
  for (const f of list) { const row = { key: Math.random().toString(36).slice(2), name: f.name || '粘贴的图片.png', size: f.size, busy: true, url: /^image\//.test(f.type) && f.size < 3e7 ? URL.createObjectURL(f) : '' }; S.files.push(row); foot();
    fetch('/api/assistant/upload?name=' + encodeURIComponent(row.name), { method: 'POST', headers: { 'X-Studio-Token': window.STUDIO_TOKEN, 'Content-Type': 'application/octet-stream' }, body: f }).then(async r => { const v = await window.STUDIO_ANSWER(r); if (!r.ok) throw Error(v.error || '附件添加失败。'); row.id = v.id; row.busy = false; foot(); }).catch(e => { S.files = S.files.filter(x => x !== row); foot(); fail(e); }); }
}
/* 重试与确认大纲发送的是另一段话，正在写的草稿和它的附件留在原处 */
async function send(said = null, again = false) {
  const own = said === null, text = own ? S.text : said, held = own ? [...S.files] : []; const l = linkOf(pick.link); if (S.running) return; if (!pid()) return toast('请先打开一个模组。', 'note'); if (!l) return look(true); if (!text.trim() && !held.length && !again || held.some(f => f.busy)) return;
  const c = context(), off = S.off, at = pid(); c.items = c.items.filter(x => !off.has(x.table + x.id)); if (c.line && off.has('line' + c.line.split(' ')[0])) delete c.line; const files = held.map(({ id, name }) => ({ id, name })); S.running = true; S.ending = false; S.held = []; stick = true; foot();
  try {
    if (D.save.dirty()) await D.save.run({ quiet: true }); connect();
    const s = await api('/send', { id: S.sid || undefined, project: at, text: text.trim(), files, context: c, link: pick.link, model: pick.model || modelOf(l, null)?.id || null, effort: pick.effort, mode: project()?.readOnly ? 'read' : mode, work, again: again || undefined, spoken: own && S.spoken || undefined }); if (own) S.spoken = false; if (pid() !== at) return; S.sessions = [s, ...S.sessions.filter(x => x.id !== s.id)]; if (S.sid !== s.id) { S.sid = s.id; S.items = []; const early = S.held; S.held = []; for (const e of early) if (e.s === s.id) onEvent(e); keep(); }
    for (const f of held) if (f.url) URL.revokeObjectURL(f.url); S.files = S.files.filter(f => !held.includes(f)); if (own && text === S.text) { S.text = ''; const box = root.querySelector('textarea'); box.value = ''; grow(box); } S.off = new Set(); draw(); foot();
  } catch (e) { S.running = false; foot(); fail(e); }
}
/* 开始、继续或重写一次编写 */
async function begin(given) {
  if (S.running) return; S.running = true; S.ending = false; draw(); foot();
  try { if (D.save.dirty()) await D.save.run({ quiet: true }); connect(); const s = await api('/session', { id: S.sid, project: pid(), ...given }); S.sessions = [s, ...S.sessions.filter(x => x.id !== s.id)]; draw(); foot(); } catch (e) { S.running = false; draw(); foot(); throw e; }
}
const reply = (id, value) => { stick = true; return api('/answer', { id: S.sid, ask: id, value }).catch(fail); };   // 答复以后接着看进展
/* 读取期间到达的消息先留着，读完再补上；又点了别的对话时，先前的读取作废 */
async function load(id) {
  const wait = S.wait = id ? { id, list: [] } : null, same = id === S.sid; if (!same) S.next = false;
  if (!id) { S.sid = null; S.items = []; S.usage = null; S.running = false; } else { let r; try { r = await api('/session', { action: 'open', id, project: pid() }); } catch (e) { if (S.wait === wait) S.wait = null; throw e; } if (S.wait !== wait) return; S.wait = null; S.sid = id; S.items = r.items; S.running = r.running; if (!same) S.usage = null; for (const e of wait.list) onEvent(e); }
  if (!same || !id) { S.grown = new Set(); stick = true; } keep(); choose(); draw(); foot();
}
/* 其他模组的对话：先切换到那个模组再接着谈，助手修改的就是眼前的模组。整页在切换期间保持展开 */
let moving = false;
async function visit(id) {
  const s = S.sessions.find(x => x.id === id), to = s ? home(s) : pid(); if (!to || to === pid()) return load(id);
  const v = talks(), old = v[to]; v[to] = id; sessionStorage[TALK] = JSON.stringify(v); moving = true;   // 切换完成后，打开的就是记下的这一个
  try { await window.STUDIO_NAV.openProject(to); } finally { moving = false; }
  if (pid() !== to) { const v = talks(); if (old) v[to] = old; else delete v[to]; sessionStorage[TALK] = JSON.stringify(v); }
}
/* 换到别的模组再回来，或窗口重新载入以后，仍停在原来的对话 */
const TALK = 'studio-ai-talk', talks = () => { try { return JSON.parse(sessionStorage[TALK] || '{}'); } catch { return {}; } }, keep = () => { const v = talks(); if (S.sid) v[pid()] = S.sid; else delete v[pid()]; sessionStorage[TALK] = JSON.stringify(v); }, back = () => { const id = talks()[pid()]; return id ? load(id).catch(() => load(null)) : null; };
function take(v) { Object.assign(S, { links: v.links, sessions: v.sessions, settings: v.settings, keys: v.keys, ready: true }); if (!S.seq) S.seq = v.seq; draw(); }
async function look(refresh = false) { if (refresh) { S.ready = false; draw(); } take(await api('?' + new URLSearchParams({ project: pid() || '', ...(refresh ? { refresh: 1 } : {}) }))); choose(); draw(); foot(); }
const undo = async (turn, said = '已完成。') => { const r = await api('/undo', { id: S.sid, turn }); toast(r.kept ? `已处理，其中 ${r.kept} 条内容在此之后又被修改过，已保留现状。` : said); };
/* 写成的一章：撤回、恢复与重写。一章总是整章撤回、整章恢复，写入后的修改也在其中 */
async function chapter(b, i, key) {
  const row = () => (S.items.find(x => x.id === i.id) || i).rows.find(r => r.key === key), r = row(), done = r.state === 'done', older = r.below?.length, away = r.ahead?.length, name = `“${r.title || '未命名'}”`;
  const it = await menu(b, [...(r.turn ? [{ label: '撤回本章', icon: 'undo', note: older ? '恢复重写前的内容' : '模组恢复到写入本章之前', v: 'back' }] : []), ...(away ? [{ label: '恢复本章', icon: 'redo', note: '恢复撤回前的内容', v: 'forth' }] : []), { label: '重写本章', icon: 'refresh', note: done ? '写成后替换现有内容' : '按大纲重新编写', v: 'again' }]); if (!it) return;
  if (it.v !== 'again') {
    const back = it.v === 'back'; if (back && !await ask({ title: '撤回本章', text: older ? '本章恢复到重写之前。现有内容连同写入后的修改可随时恢复。' : '本章连同写入后的修改从模组中移除，可随时恢复。以本章为前置的章在恢复或重写之前不会触发。', yes: '撤回', danger: true })) return;
    if (D.save.dirty()) await D.save.run({ quiet: true }); const now = row(); return undo(back ? now.turn : now.ahead.at(-1), back && older ? `已恢复重写前的${name}。` : `${back ? '已撤回' : '已恢复'}${name}。`);
  }
  const wish = await ask({ title: '重写本章', text: `${name}按大纲重新编写，其他章保留。${done ? '写成后替换现有内容，写入后的修改一并替换，撤回本章即可恢复。' : away ? '撤回前的内容不再保留。' : ''}`, input: { placeholder: '编写要求，可留空', max: 500 }, yes: '重写' }); if (wish !== false) await begin({ action: 'write-again', run: i.id, key, wish: wish.trim() });
}
async function click(e) {
  const b = e.target.closest('[data-a]'); if (!b || b.disabled) return; const { a, k } = { a: b.dataset.a, k: b.dataset.k };
  if (e.detail > 1 && ['undo', 'stop', 'answer', 'late', 'retry', 'forget', 'onward', 'leftover'].includes(a)) return;   // 双击的第二下会落在刚换上来的按钮上，例如发送变成停止、撤回变成恢复
  try {
    if (a === 'close') return show(false); if (a === 'mini' || a === 'page' || a === 'float') return turn(a === 'page' && shape === 'page' ? 'float' : a); if (a === 'new') return load(null).then(() => root.querySelector('textarea').focus()); if (a === 'settings') return settings(); if (a === 'grow') { const key = /^\d+$/.test(k) ? Number(k) : k, row = b.closest('.ai-wr li'), more = !S.grown.delete(key); if (more) S.grown.add(key); if (more && !row) stick = false; draw(); if (more && row) requestAnimationFrame(() => reveal(row)); return; }   // 展开的内容向下伸展，点击的地方不动
    if (a === 'bottom') { stick = true; return draw(); } if (a === 'off') { S.off.add(k); return foot(); } if (a === 'unfile') { S.files.splice(Number(b.dataset.i), 1); return foot(); } if (a === 'file') return root.querySelector('input[type=file]').click();
    if (a === 'idea') { fill(b.dataset.v).focus(); return foot(); } if (a === 'again') return look(true); if (a === 'login') return login(b.dataset.id || pick.link); if (a === 'models') return models(b); if (a === 'guide') return guide();
    if (a === 'open') return visit(b.dataset.id); if (a === 'tut') { const t = S.items[Number(k)]; turn('mini'); await D.need('guide'); return window.DeskGuide.play(t, () => { if (S.open && shape === 'mini') turn('float'); }); }
    if (a === 'stop') { S.next = false; return stop(); } if (a === 'onward') return await begin({ action: 'write-on', run: S.items[Number(k)].id }); if (a === 'leftover') return send(leftover(S.items[Number(k)])); if (a === 'chapter') return b.ariaDisabled === 'true' ? null : await chapter(b, S.items[Number(k)], b.dataset.v); if (a === 'answer') { const i = S.items.find(x => x.id === b.dataset.ask); if (i?.form) { b.disabled = true; try { await decide(i, b.dataset.v); } catch (e) { b.disabled = false; throw e; } } return reply(b.dataset.ask, b.dataset.v); } if (a === 'late') return await later(S.items.find(x => x.id === b.dataset.ask), b.dataset.v);
    if (a === 'outline') { if (shape === 'page') turn('float'); return window.DeskShell.openRecord('StoryOutlineCfg', b.dataset.id, ''); } if (a === 'forget') { await api('/memory', { action: b.dataset.v, id: b.dataset.id }); return; }
    if (a === 'way') { if (work === b.dataset.v) return; work = b.dataset.v; foot(); return S.sid ? change({ work }) : take(await api('/settings', { work, project: pid() })); } if (a === 'go') return window.DeskShell.openRecord(b.dataset.table, String(b.dataset.id), '');
    if (a === 'undo') return await undo(b.dataset.turn); if (a === 'retry') { const last = [...S.items].reverse().find(i => i.k === 'user'); if (last) return send(last.text || (last.files?.length ? '' : '请继续。'), true); }
    if (a === 'zoom') { const d = document.createElement('dialog'); d.className = 'ai-zoom'; d.innerHTML = `<img src="${esc(b.src)}" alt="">`; d.onclick = () => { d.close(); d.remove(); }; document.body.append(d); return d.showModal(); }
    if (a === 'use') { fill(`将刚才生成的图片（${S.items[Number(k)].path}）导入模组，用作`).focus(); return foot(); }
    if (a === 'list') {
      const [own, rest] = past(), talk = (s, note) => ({ label: s.title || '新对话', note, on: s.id === S.sid, icon: s.running ? 'refresh' : 'chat', v: ['open', s.id] }), it = await menu(b, [{ label: '新对话', icon: 'plus', v: ['new'] }, ...(S.sid ? [{ label: '重命名', icon: 'edit', v: ['name'] }, { label: '删除当前对话', icon: 'trash', danger: true, v: ['cut'] }] : []), { label: 'AI 助手设置', icon: 'gear', v: ['set'] }, { label: '助手记忆', icon: 'star', v: ['memory'] }, { label: '操作引导', icon: 'help', v: ['guide'] }, '-', { head: '历史对话' }, ...own.slice(0, 24).map(s => talk(s, linkOf(s.link)?.name || '')), ...(own.length ? [] : [{ label: S.ready ? '暂无历史对话' : '正在读取', icon: 'chat', disabled: true }]), ...(rest.length ? [{ head: '其他模组' }, ...rest.slice(0, 12).map(s => talk(s, modOf(s)))] : [])], { cls: 'ai-models' }); if (!it) return;
      if (it.v[0] === 'new') return load(null); if (it.v[0] === 'set') return settings(); if (it.v[0] === 'memory') return window.STUDIO_OPEN_SETTINGS('memory'); if (it.v[0] === 'guide') return guide(); if (it.v[0] === 'open') return visit(it.v[1]); if (it.v[0] === 'name') { const n = await ask({ title: '重命名对话', input: { value: S.sessions.find(s => s.id === S.sid)?.title || '', max: 60 }, yes: '确定' }); if (n) { take(await api('/session', { action: 'rename', id: S.sid, title: n, project: pid() })); draw(); } return; }
      if (await ask({ title: '删除对话', text: '对话记录、附件与撤回记录将一并删除，模组内容不受影响。', yes: '删除', danger: true })) { take(await api('/session', { action: 'delete', id: S.sid, project: pid() })); return load(null); }
    }
  } catch (x) { fail(x); }
}

/* ── 推送 ── */
let tables = null, soon = 0;
function onEvent(e) {
  if (e.n) S.seq = e.n; if (e.t === 'beat') return; if (e.t === 'lost') { if (S.sid) load(S.sid).catch(() => {}); return; } if (e.t === 'links') return void look().catch(() => {});
  if (e.t === 'data') { if (e.project === pid()) { tables = [...(tables || []), ...e.files.map(f => f.split('/').pop().replace(/\.json$/, ''))]; clearTimeout(soon); soon = setTimeout(() => { const list = tables; tables = null; D.save.sync(list).then(() => window.DeskShell?.refreshIndex?.()).catch(x => console.error(x)); }, 220); } return; }
  if (e.t === 'quota') { if (e.link) { tank[e.link] = { rows: e.rows, at: Date.now() }; if (shape === 'page') side(); foot(true); } return; } if (e.t === 'work') { if (e.project === pid()) setTimeout(() => glow(e.rows), 420); return; }
  if (e.t === 'open') { if (e.project === pid() && S.settings.follow !== false && !document.querySelector('dialog[open]')) setTimeout(() => window.DeskShell.openRecord(e.table, e.id, ''), 500); return; }
  if (e.item?.k === 'ask' && !('answer' in e.item) && (!S.open || e.s !== S.sid) && !(S.running && !S.sid)) toast(`${S.sessions.find(x => x.id === e.s)?.title ? `对话“${S.sessions.find(x => x.id === e.s).title}”` : 'AI 助手'}正在等待确认。`, 'note');
  if (e.item?.k === 'write') { const s = S.sessions.find(x => x.id === e.s), on = e.item.state === 'run'; if (s && !!s.writes !== on) { s.writes = on; if (on && home(s) === pid()) D.save.nudge(); } }   // 编写期间作者的修改随手保存，写下一章时以此为准
  if (S.wait && e.s === S.wait.id && e.s) S.wait.list.push(e); if (e.t === 'state') { const s = S.sessions.find(x => x.id === e.s); if (s) { s.running = e.running; s.title = e.title || s.title; } else if (!S.running) look().catch(() => {}); if (!S.sid && S.running) S.held.push(e); if (e.s === S.sid) { S.running = e.running; S.ending = false; draw(); foot(); if (!e.running && S.next) { S.next = false; if (S.text.trim() || S.files.length) send(); } } if (!e.running) setTimeout(() => fuel(pick.link, true), 1500); mark(); return; } if (e.t === 'usage') { if (e.s === S.sid) { S.usage = e; foot(true); } return; }
  if (e.s !== S.sid) { if (S.running && !S.sid) S.held.push(e); return; } if ('add' in e) { const x = S.items[e.i], have = x?.text?.length ?? -1; if (e.at > have) return S.wait?.id === S.sid ? undefined : void load(S.sid).catch(() => {}); if (e.at + e.add.length > have) x.text = x.text.slice(0, e.at) + e.add; } else if (e.item) S.items[e.i] = hold(S.items[e.i], e.item); draw();
}
/* 作者正展开看的正文，写入模组以后仍留在原处，收起后不再显示。刚写成的一章有一道光掠过，只此一次；重写没有写成时，原有的一版不算 */
const hold = (old, item) => { if (item.k === 'write' && old?.k === 'write') for (const r of item.rows) { const was = old.rows.find(x => x.key === r.key); if ((r.state === 'done' || r.state === 'look') && was && (was.fresh || r.turn && r.turn !== was.turn)) r.fresh = true; if (was?.text && !r.text && S.grown.has(item.id + '.' + r.key)) Object.assign(r, { text: was.text, held: true }); } return item; };
/* 作者正看着的页面上，刚被改过的字段、台词和条目亮一下 */
function glow(rows) { if (shape === 'page') return; const hit = new Set(); for (const r of rows) { for (const f of r.fields || []) for (const n of document.querySelectorAll(`[data-hot="${CSS.escape(`${r.table}|${r.id}|${f}`)}"],[data-hot^="${CSS.escape(`${r.table}|${r.id}|${f}.`)}"]`)) hit.add(n); if (r.table === 'TalkCfg') document.querySelectorAll(`#talk-list .talk-card[data-id="${CSS.escape(String(r.id))}"]`).forEach(n => hit.add(n)); document.querySelectorAll(`.li[data-row="${CSS.escape(String(r.id))}"]`).forEach(n => { if (window.DeskHost?.page?.table === r.table) hit.add(n); }); } let i = 0; for (const n of hit) { n.style.setProperty('--lit', Math.min(12, i++) * 60 + 'ms'); if (n.classList.contains('ai-lit')) continue; n.classList.add('ai-lit'); setTimeout(() => n.classList.remove('ai-lit'), 2600); } }
/* 一条长连接收全部消息。断开后自动接上，从上次的位置继续；正在回复而十秒没有接上时说明一次 */
async function connect() {
  if (alive) return; alive = true; let lost = 0;
  while (S.open || S.sessions.some(s => s.running) || S.running) {
    try { stream = new AbortController(); const r = await fetch('/api/assistant/stream?after=' + S.seq, { headers: { 'X-Studio-Token': window.STUDIO_TOKEN }, signal: stream.signal }), reader = r.body.getReader(), text = new TextDecoder(); if (!r.ok) throw Error(r.status); let rest = ''; for (;;) { const { done, value } = await reader.read(); if (done) break; lost = 0; rest += text.decode(value, { stream: true }); const lines = rest.split('\n'); rest = lines.pop(); for (const l of lines) if (l) { try { onEvent(JSON.parse(l)); } catch (x) { console.error(x); } } if (!S.open && !S.running && !S.sessions.some(s => s.running)) stream.abort(); } } catch { if (++lost === 8 && S.running) toast('与编辑器服务的连接已中断，正在重新连接。', 'note'); await new Promise(ok => setTimeout(ok, 1200)); }
  } alive = false;
}
const mark = () => { const b = document.querySelector('[data-do=ai]'); if (b) { b.toggleAttribute('data-live', S.running || S.sessions.some(s => s.running)); b.setAttribute('aria-pressed', S.open); } };

/* ── 开合 ── */
async function show(on = !S.open, text = null, voice = false) {
  if (!root) shell(); const seen = S.open; S.open = on; if (seen !== on || on && root.hidden) rise(on); if (voice && seen) return; if (!seen) shape = voice ? 'mini' : text !== null ? 'float' : D.state.get('ai-shape', 'float'); else if (text !== null && shape === 'mini') shape = 'float'; seat(); D.state.set('ai-open', on); mark(); if (!on) return; draw(); foot(); if (S.ready) { connect(); look().catch(() => {}); } else { await look().catch(fail); connect(); /* 先知道现在到哪一条，窗口重新载入后不重放以前的消息 */ if (!S.sid && !S.running) await back(); } window.DeskVoice?.look().catch(() => {}); if (shape === 'mini') return;
  const box = root.querySelector('textarea'); if (text !== null) { fill(text); foot(); } box.focus({ preventScroll: true });
}
/* 快捷键：没开就打开；开着但光标在别处就移过来；光标已在里面则关上 */
const key = () => !S.open || root.contains(document.activeElement) ? show() : shape === 'mini' ? turn('float') : root.querySelector('textarea').focus({ preventScroll: true });
let was = null; const moved = () => { const now = here() + '|' + (stage() ? window.STUDIO_DOC.S.event + ',' + window.STUDIO_DOC.S.selected : window.DeskHost?.page?.id) + '|' + (window.DeskHost?.page?.ui?.pick?.length || 0); if (now !== was) { was = now; if (S.open) { foot(); if (!S.items.length) draw(); } } };
setInterval(() => { if (S.open && !document.hidden) { moved(); mark(); } }, 500); addEventListener('resize', () => { if (S.open) seat(); }); addEventListener('desk-page', () => { if (S.open && shape === 'page' && !moving) turn('float'); });
addEventListener('studio-project-ready', () => { if (S.project !== pid()) { S.project = pid(); if (S.ready) { const id = talks()[pid()]; Object.assign(S, { sid: null, items: [], usage: null, running: false, next: false, wait: null, grown: new Set() }); draw(); foot(); look().then(() => id && load(id)).catch(() => {}); } } });
S.project = pid(); window.DeskAI = { show, key, turn, agreed(id, v = 'only') { const i = S.items.findLast(x => x.k === 'ask' && x.form === 'outline' && !('answer' in x) && x.outline === Number(id)); return i && reply(i.id, v === 'only' && !whole(i) ? 'yes' : v); }, ask: text => show(true, text), send: async text => { await show(true); if (!S.running) return send(text); }, refresh: () => look(true), get writing() { return S.sessions.some(s => s.running && s.writes && home(s) === pid()); }, link: () => pick.link || S.settings.last?.link || null, model: () => pick.model || modelOf(linkOf(pick.link), null)?.id || null, heard, halt, get state() { return S; } };
if (D.state.get('ai-open', false) && pid()) show(true).then(() => document.activeElement?.blur?.()).catch(() => {});
})();
