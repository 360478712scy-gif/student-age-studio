'use strict';
/* 界面上的话一律是中文。程序、浏览器、系统或外部服务给出的英文先在这里换成中文：认得的说明原因，认不得的只说没有完成。
   原文不显示，由 STUDIO_KEEP 写进错误日志。凡是把错误显示给作者的地方都经过 STUDIO_TELL：换成中文，原文同时留底。
   只换说法、不留底的用 STUDIO_WORDS；读取本地服务的回答用 STUDIO_ANSWER。tests/wording.cjs 逐个检查各处界面脚本。 */
(() => {
const HAN = /[\u3400-\u9fff]/, PLAIN = '操作未完成，请重试。详细原因已写入错误日志。';
/* 英文句子的特征：出错的类名，或常见的虚词。只由名称组成的一段不算，例如 Claude Code、GPT-6.3 Astra、StudentAge_Data */
const SPOKEN = /\b(?:is|are|was|were|be|been|not|no|a|an|the|to|of|for|in|at|on|by|with|from|as|and|or|but|if|while|during|this|that|it|its|you|your|we|can|cannot|can't|could|couldn't|did|didn't|does|doesn't|don't|has|have|had|must|should|will|would|please|failed|failure|fails|error|errors|invalid|illegal|fail|fault|busy|unable|expected|unexpected|undefined|null|denied|refused|found|missing|unknown|unsupported|aborted|exceeded|timeout|timed|required|exists|empty|bad|wrong|too|already|only|try|again|incorrect|provided|expecting|unterminated|returned|exited|closed|broken|corrupt|corrupted|truncated|incomplete|mismatch|expired|unauthorized|forbidden|overloaded|unavailable|insufficient|exceeds|reached|disconnected|suspended|disabled|rejected|terminated|crashed|killed|cancelled|canceled|blocked|interrupted|unreachable|offline|locked|overflow|violation|exception|unexpectedly|deprecated|before|after|without|when|because)\b|\b[A-Z][A-Za-z]*(?:Error|Exception|Warning)\b|\bE(?:ACCES|NOENT|PERM|EXIST|NOSPC|BUSY|IO|PIPE|MFILE|INVAL|NOTFOUND|ADDRINUSE|CONNREFUSED|CONNRESET|TIMEDOUT)\b|\b(?:Service|Gateway|Payload|Content|Entity|URI|Method|Length|Precondition|Unprocessable) (?:Unavailable|Time-?out|Too|Not|Required|Failed|Entity|Content)\b|\b(?:net::)?ERR_[A-Z_]+\b|\b(?=[A-Z_]*(?:ERROR|FAILED|LOST|DENIED|REFUSED|OUT_OF_MEMORY|TIMED?_?OUT))[A-Z]+(?:_[A-Z]+)+\b|\[object \w+\]|\bHTTP Error\b|^[\W\d]*(?:Error|Failed|Failure|Invalid|Unable|Cannot|Can't|Could|Unexpected|Unknown|Unsupported|Missing|No|Not|Access|Permission|Request|Internal|Bad|Please|Incorrect|Overloaded|Forbidden|Unauthorized|Timeout|Timed|Aborted|Insufficient|Expecting|Unterminated|Extra data|Illegal|Broken|Remote|Command|Conflict|Exception|Traceback|Fail|Busy|Killed|None|Operation|Connection|Network|Socket|Proxy|Payment|Upgrade|Expectation|Range|Loop|Rate|Quota|Retry|Duplicate|Premature|Interrupted|Cancell?ed|Locked|Gone|Unavailable|Crashed|Panic|Too|You|Your|There|This|Something)\b/;
/* 中文里单独的一个英文词多半是名称，说的是出错时才算话：“缺少参数：to、from。”照原样，“读取失败：timeout”要换 */
const ALONE = /^\W*(?:[Ff]ailed|[Ff]ailure|[Ee]rrors?|[Ii]nvalid|[Ii]llegal|[Uu]nexpected|undefined|null|[Dd]enied|[Rr]efused|[Uu]nknown|[Uu]nsupported|[Aa]borted|[Ee]xceeded|[Ee]xception|[Cc]onflict|[Ff]ail|[Bb]usy|None|[Tt]imeout|[Oo]verloaded|[Uu]nauthorized|[Ff]orbidden|[Uu]navailable|[Cc]orrupted|[Tt]runcated|[Dd]isconnected|[Tt]erminated)\W*$|\b[A-Z][A-Za-z]*(?:Error|Exception|Warning)\b|\bE[A-Z]{3,}\b|\bERR_[A-Z_]+\b|\b[A-Z]+(?:_[A-Z]+)+\b/;
/* 整段没有中文时，只要有一个写法普通的英文词就不是名称 */
const ORDINARY = /(?<![\w.\-\/])[a-z]{3,}(?![\w.\-\/])|\b[a-z]+(?:_[a-z]+)+\b/;
/* 该有内容的地方缺了内容：含有它的一段不显示 */
const LOST = /(?<![\w.])undefined(?![\w.])|\[object \w+\]/;
/* 判断之前先去掉引号里的名称、路径与文件名：它们里面的英文不是话 */
const bared = text => text.replace(/[“《「][^”》」]*[”》」]/g, '').replace(/(?<![A-Za-z0-9_:\\\/])(?:[A-Za-z]:)?[\\\/](?:[^\s，。；：（）“”\\\/]+(?: [^\s，。；：（）“”\\\/]+){0,5}[\\\/])+(?:[^\\\/，。；：、（）“”'"\n]{0,80}?\.[A-Za-z][A-Za-z0-9]{1,4}(?=\s*(?:[，。；：、）\n]|$))|[^\s，。；：（）“”]*)/g, ' ').replace(/(?<![^\s，。；：（）“”])[^\s，。；：（）“”]*[\\/](?:[^\\\/，。；：、（）“”'"\n]{0,80}?\.[A-Za-z][A-Za-z0-9]{1,4}(?=\s*(?:[，。；：、）\n]|$))|[^\s，。；：（）“”]*)/g, ' ').replace(/(^|[，。；：、（\n])(?!\s*(?:error|failed|failure|invalid|unable|cannot|can't|could|unexpected|unknown|unsupported|missing|no|not|access|permission|request|bad|getaddrinfo)\b)[^\\\/，。；：、（）“”'"\n]{0,80}?\.[A-Za-z][A-Za-z0-9]{1,4}(?=\s*(?:[，。；：、）\n]|$))/gi, '$1 ').replace(/(?<![\w\-])[\w\-]+\.[A-Za-z]\w{1,5}\b/g, ' '), spoken = text => SPOKEN.test(bared(text));
/* 是不是用中文说的。外来的报错里常带着中文的名称、路径与文件内容：引号、路径与文件名里的不算；没有中文标点、又夹着一句英文的，也不算 */
const named = text => bared(text).replace(/'[^]*'|"[^]*"/g, ' ').replace(/(?<![^\s'"“”，。；：])[^\s'"“”，。；：]+\.[A-Za-z][A-Za-z0-9]{1,4}(?![A-Za-z0-9])/g, ' '), chinese = text => { const t = named(text); return /[，。；：！？、（）]/.test(t) ? HAN.test(text) : HAN.test(t) && (/^\s*[\u3400-\u9fff][^]*[\u3400-\u9fff]\s*$/.test(t) || !(/(?<![A-Za-z])[A-Za-z]{2,}[ ,:]+[A-Za-z]{2}/.test(t) && SPOKEN.test(t))); };
const foreign = text => spoken(text) || !chinese(text) && ORDINARY.test(bared(text));
const KNOWN = [
  [/failed to fetch|fetch failed|load failed|network ?error|network request failed|err_(?:connection|network|internet|empty)|connection (?:was )?(?:refused|reset|closed|abort|lost|error|failed)|closed connection|econnre|(?:could not|cannot|unable to) connect|socket hang up|getaddrinfo|enotfound|name or service not known|nodename nor servname|network is unreachable|no route to host|broken pipe|epipe|disconnected/i, '无法连接，请检查网络后重试。'],
  [/abort|cancell?ed/i, '操作已取消。'], [/timed? ?out|etimedout/i, '等待时间过长，操作已停止，请重试。'], [/quota|no space|enospc|disk (?:is )?full/i, '存储空间不足，请清理磁盘后重试。'], [/out of memory|allocation (?:failed|size)|cannot allocate memory/i, '内存不足，请关闭其他程序后重试。'],
  [/read-only file system/i, '磁盘为只读，无法写入。'], [/not ?allowed|not permitted|permission|access (?:is )?denied|eacces|eperm|security ?error|forbidden|unauthori[sz]ed/i, '没有访问权限，请检查系统设置后重试。'],
  [/used by another|ebusy|resource busy|resource temporarily unavailable|locked/i, '文件正被其他程序占用，请关闭后重试。'],
  [/not ?found ?error|no such (?:file|device)|enoent|(?:file|device) not found|does not exist|cannot find the/i, '未找到所需的文件或设备。'],
  [/not ?supported|unsupported|unable to decode|decod(?:e|ing)|no supported source|media_err|encoding ?error|unidentified image|cannot identify image/i, '文件格式不受支持，无法读取。'],
  [/(?<!\.)json|unexpected (?:token|end|non-whitespace)|expecting (?:value|property|[\',":])|unterminated string|extra data/i, '内容格式有误，无法读取。'],
  [/truncated|corrupt|broken (?:data|png|file)|premature|invalid data found|not a zip|incorrect header|malformed|not a database/i, '文件不完整或已损坏，无法读取。'], [/certificate|ssl|tls/i, '无法建立安全连接，请检查网络与系统时间。'],
];
/* 程序自身的差错、浏览器要求先点击页面，也写着“找不到”“不允许”，说的不是文件与权限，不拿来当作原因 */
const OWN = /failed to execute '\w+' on '(?:node|element|document|html|range|selection|domtoken|css|svg|canvas|character)|circular structure|cyclic structure|object can ?not be found here|didn't interact|user (?:gesture|activation)/i;
const known = text => OWN.test(text) ? '' : KNOWN.find(([r]) => r.test(text))?.[1];
/* 配置表在游戏里以文件命名（EvtCfg），给作者看时用页面上的名称：“事件”，其中一条写作“事件” 123。文件名（EvtCfg.json）与直引号里写给 AI 工具的照原样 */
const TABLE = /“?(?<![\w.\/\\"'-])([A-Z]\w*Cfg)(?![\w.\/\\"'-])”?(?: ?#(\d+)(?: · [A-Za-z]\w*)?)?(?: (?=[\u3400-\u9fff]))?/g, tables = text => text.replace(TABLE, (all, t, id) => `“${window.Desk?.tableLabel?.(t, '') || t + '.json'}”${id ? ' ' + id : ''}`);
/* 中文里夹着的英文句子连同它前面的冒号一起去掉；引号、书名号、路径与文件名原样保留 */
const cut = text => {
  let last = ''; const parts = text.split(/(?<=[。；：，、！？）\n])|(?=[（])/), out = [];
  for (const p of parts) { const bare = bared(p); if (LOST.test(p) || !HAN.test(named(p)) && SPOKEN.test(HAN.test(bare) ? bare.replace(/'[^']*'|"[^"]*"/g, ' ') : bare) && (/\S\s+\S/.test(p) || ALONE.test(bare))) { last += bare || p; const tail = /[）\n]$/.exec(p)?.[0]; if (out.length) out[out.length - 1] = out.at(-1).replace(/[：，、（]+$/, tail === '）' ? '' : '。') + (tail === '\n' ? tail : ''); } else if (HAN.test(bare) && /[A-Za-z]{2}/.test(bare)) { const q = p.replace(/(^|[\u3400-\u9fff：，。；])\s*((?:[A-Za-z][\w'’.\-]*[:,]?\s+){2,}[A-Za-z(\['"][^\u3400-\u9fff：，。；]*)/g, (all, a, eng) => spoken(eng) ? (last += eng, a) : all).replace(/\s*\b(?:[A-Z][A-Za-z]*)?(?:Error|Exception)\b[:：]?\s*/g, eng => (last += eng, '')); out.push(q); } else out.push(p); }
  const said = out.join('').replace(/（\s*）/g, '').replace(/([。！？])[。，；：]+/g, '$1').replace(/[：，、]\s*$/, '。').trim(); return [said, last];
};
function words(value, other = PLAIN) {
  const raw = String(value?.message ?? value ?? '').replace(/\[(?:WinError|Errno) -?\d+\]\s*/g, '').trim(), kind = value?.name && value.name !== 'Error' ? value.name + ' ' : '', own = value === Object(value);
  /* 窗口自己连不上的只有本地服务；服务写来的文字里说的是外面的网络。JSON 哪里有误，浏览器说明时一并写出 */
  const at = own && /\(line (\d+) column (\d+)\)/.exec(raw), cause = text => { const why = known(text); return own && why ? why.replace('无法连接，请检查网络后重试。', '无法连接编辑器的本地服务，请重新打开拾光工坊。').replace('格式有误', m => at ? `${m}（第 ${at[1]} 行第 ${at[2]} 列）` : m) : why; };
  if (!raw) return cause(kind) || other; if (!chinese(raw)) return own || foreign(raw) ? cause(kind + raw) || other : raw;   // 出错的对象不是用中文说的，一律换掉；单独的名称与数字照原样
  if (!/[A-Za-z]{2}/.test(raw)) return raw;
  const text = tables(raw), [said, lost] = cut(text); if (!lost) return text; const why = cause(lost); return !HAN.test(said) ? why || other : why && !said.includes(why.slice(0, 6)) && said.length < 60 ? said.replace(/[。！？]?$/, '。') + why : said;
}
/* 原文记进错误日志，同样的一条不重复记。写不进去也不再打扰作者 */
const kept = new Set(), idle = e => e?.name === 'AbortError' && /abort|interrupt/i.test(e.message) || /^ResizeObserver loop/.test(e?.message ?? e);   // 主动取消的读取与浏览器自己的提醒，不算出错
/* Safari 内核的 stack 只有位置，没有错误的名称与说明：缺少时补在前面 */
function full(e) { if (e !== Object(e)) return String(e ?? ''); const said = `${e.name || e.constructor?.name || 'Error'}${e.code && (!e.name || typeof e.code === 'string') ? ' ' + e.code : ''}: ${e.message || ''}`, trail = String(e.stack || ''); return trail && trail.includes(e.message || e.name) ? trail : trail ? said + '\n' + trail : said; }
function keep(error, where = '') {
  const text = full(error).slice(0, 4000), key = text.slice(0, 200); if (!text || kept.has(key) || kept.size > 40 || idle(error) || HAN.test(String(error?.message ?? error)) && !foreign(String(error?.message ?? error))) return; kept.add(key);
  try { fetch('/api/error-logs/window', { method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json', 'X-Studio-Token': window.STUDIO_TOKEN || '' }, body: JSON.stringify({ text, where: String(where || location.pathname).slice(0, 200) }) }).catch(() => {}); } catch { /* 服务已经停止 */ }
}
window.addEventListener('error', e => { if (e.error || e.message && e.target === window) keep(e.error || e.message, `${e.filename || ''}:${e.lineno || ''}`); });
window.addEventListener('unhandledrejection', e => keep(e.reason, 'promise'));
/* 说给作者的话：换了说法的留下原文 */
const tell = (value, other, where) => { const said = words(value, other); if (said !== String(value?.message ?? value ?? '').trim()) keep(value, where); return said; };
/* 本地服务的回答。读不成 JSON 时说明是哪一方的问题 */
const answer = async r => { try { return await r.json(); } catch (e) { if (e?.name !== 'SyntaxError') throw e; keep(e, r.url); throw Error('本地服务返回了无法读取的结果。'); } };

/* ── 浏览器自带的填写提示 ── 必填、字数、格式的气泡按系统的语言显示，在它出现之前换成中文；再次输入时清掉，由浏览器重新检查 */
const LACK = v => v.valueMissing ? '此项为必填内容。' : v.tooLong ? '内容超出字数上限。' : v.tooShort ? '内容少于最低字数。' : v.rangeUnderflow || v.rangeOverflow || v.stepMismatch ? '数值超出可用范围。' : v.typeMismatch || v.patternMismatch || v.badInput ? '内容格式有误。' : '';
window.addEventListener('invalid', e => { const n = e.target; n.setCustomValidity?.(LACK(n.validity || {})); }, true);
for (const name of ['input', 'change']) window.addEventListener(name, e => { if (e.target?.validity?.customError) e.target.setCustomValidity(''); }, true);
window.STUDIO_WORDS = words; window.STUDIO_KEEP = keep; window.STUDIO_TELL = tell; window.STUDIO_ANSWER = answer;
})();
