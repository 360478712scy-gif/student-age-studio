/* 人物的各类图片：每一类用哪张图、怎样更换，以及批量导入时按文件名认出服装和表情。
   配套图片的命名与 CfgExtension 一致；只有剧情立绘带位置和大小。 */
(() => {
'use strict';
const kinds = [{ id: 'portrait', name: '剧情立绘', adjust: true }, { id: 'half', name: '人物半身照' }, { id: 'head', name: '人物头像' }, { id: 'comic', name: 'Q 版人物' }, { id: 'comicHead', name: 'Q 版人物头像' }, { id: 'booth', name: '大头贴合影', adjust: true }, { id: 'photoButton', name: '大头贴表情按钮' }, { id: 'avatar', name: '企鹅头像' }];
const custom = p => /^(Mods|Textures|StudentAgeStudio)[\\/]/i.test(p || '');
function companion(base, suffix) { const p = base.replace(/\\/g, '/'), dot = p.lastIndexOf('.'); return dot > p.lastIndexOf('/') ? p.slice(0, dot) + suffix + p.slice(dot) : p + suffix; }
function path(person, kind, grade, gender, faces = {}, avatars = {}, cloth = 0, expression = 0) {
  if (!person) return ''; const female = person.id === 0 && gender === 2, index = female ? 1 : 0, g = ['comic', 'comicHead'].includes(kind) ? 0 : grade;
  const urls = g ? (person.url2?.length ? person.url2 : person.url) : (person.url?.length ? person.url : person.url2), base = urls?.[index] || '', face = faces[person.id * 1000 + cloth * 100 + expression] || faces[person.id * 1000 + cloth * 100];
  if (kind === 'avatar') { const icon = avatars[person.kzoneHeadId]?.icon; return icon || path(person, 'head', grade, gender, faces, avatars, cloth, expression); }
  if (kind === 'photoButton') return face?.photobooth || (custom(base) ? path(person, 'head', grade, gender, faces, avatars, cloth, expression) : base ? 'role_photo/' + base + '_' + expression : '');
  if (kind === 'portrait' || kind === 'booth') { const full = window.StudentAgeScene.portraitSource({ persons: { [person.id]: person }, faces, protagonistGender: gender }, { id: person.id, grade, cloth, face: expression }).path; return !full ? '' : custom(full) ? full : 'role_full/' + full; }
  if (!base) return ''; const suffix = kind === 'comicHead' ? 'comic' : kind; return custom(base) ? companion(base, '_' + suffix) : 'role_' + (kind === 'comicHead' ? 'comic_head' : kind) + '/' + base;
}
/* 打开系统的选择窗口；many 时可一次选多张，取消得到空列表 */
const PICTURE = /\.(png|jpe?g|webp|bmp|tga)$/i, isPicture = f => PICTURE.test(f.name) || /^image\//.test(f.type);
function choose(many = false) { return new Promise(done => { const input = document.createElement('input'); input.type = 'file'; input.multiple = many; input.accept = 'image/png,image/jpeg,image/webp,image/bmp,image/x-tga,.bmp,.tga'; input.hidden = true; document.body.append(input); const end = list => { input.remove(); done(list); }; input.onchange = () => end([...input.files]); input.oncancel = () => end([]); input.click(); }); }
async function select(ctx, kind, gender) {
  const { S, options, person, change, all } = ctx, selected = S.selected, grade = S.grade, cloth = S.cloth, expression = S.previewFace;
  if (['portrait', 'booth'].includes(kind)) return ctx.pickMedia('portrait', grade, gender);
  if (kind === 'avatar') return ctx.pickAvatar();
  const [chosen] = await choose(); if (!chosen || S.selected !== selected) return;
  const data = await new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(String(reader.result).split(',')[1]); reader.onerror = () => reject(Error('图片读取失败。')); reader.readAsDataURL(chosen); });
  if (S.selected !== selected) return; S.busy = true; ctx.notify?.();
  try {
    const image = await options.api('/api/image-import', { projectId: options.project.id, revision: S.revision, fileName: chosen.name, data }); S.revision = image.revision;
    if (S.selected !== selected) return;
    if (kind === 'photoButton') { S.busy = false; change(() => { const id = Number(selected) * 1000 + cloth * 100 + expression; S.tables.ModFaceCfg[id] = { id, name: expression ? '表情 ' + expression : '默认', icon: '', icon_xx: '', ...structuredClone(all('ModFaceCfg')[id] || {}), photobooth: image.url }; }); return; }
    const target = ['comic', 'comicHead'].includes(kind) ? 0 : grade, p = person(), slot = p.id === 0 && gender === 2 ? 1 : 0, own = target ? 'url2' : 'url', key = p[own]?.[slot] ? own : target ? 'url' : 'url2', base = p[key]?.[slot];   // 只有一个学段的立绘时，两个学段都用它：写进空着的那一格会让大小、位置与表情跟着换掉
    if (!base) throw Error('请先添加该学段的剧情立绘，再添加配套图片。');
    const result = await options.api('/api/character-companion', { projectId: options.project.id, revision: S.revision, kind: kind === 'comicHead' ? 'comic' : kind, base: custom(base) ? base : 'role_full/' + base, source: image.url }); S.revision = result.revision;
    if (S.selected !== selected) return; S.busy = false; change(() => { const row = person(); row[key] = [...(row[key] || [])]; while (row[key].length <= slot) row[key].push(''); row[key][slot] = result.url; });
  } finally { S.busy = false; ctx.notify?.(); }
}

/* ── 按文件名认位置 ── “高兴”“3”“冬季校服_高兴”“苏晚 小学 高兴”都能认。
   一个词要从头到尾都认得才算数：“不高兴”不是“高兴”。认不出的词放进 rest，两种说法对不上时得到 null，都留给作者选择。
   返回 { slot, face, grade, rest, number }：undefined 表示文件名没有提到，null 表示不能确定。 */
const PUNCTUATION = /[\s_\-—–·•.,，、。+&()[\]{}【】《》「」『』“”"'‘’~～@#|/\\:：;；]+/g;
const flat = v => String(v ?? '').normalize('NFKC').replace(PUNCTUATION, ' ').trim(), low = v => flat(v).toLowerCase(), digit = c => /\d/.test(c || '');
function recognise(file, { outfits = [], faces = [], skip = [], person = null } = {}) {
  const shown = flat(String(file).replace(/\.[^.\s]{1,5}$/, '')), text = shown.toLowerCase(), raw = shown.length === text.length ? shown : text, words = [], add = (name, kind, value) => { const t = low(name); if (t && !/^\d+$/.test(t)) words.push({ t, kind, value }); };
  for (const [slot, name] of outfits) { add(name, 'slot', slot); if (slot) { add('服装' + slot, 'slot', slot); add('服装 ' + slot, 'slot', slot); } else add('默认服装', 'slot', 0); }
  for (const [id, name] of faces) add(name, 'face', id);
  add('小学', 'grade', 0); for (const name of ['中学', '初中', '高中']) add(name, 'grade', 1); for (const name of [...skip, '立绘', '表情', '差分', '人物', '图片']) add(name, 'skip', 0);
  words.sort((a, b) => b.t.length - a.t.length);
  const hits = [], rest = []; let i = 0, start = 0, part = [];
  while (i < text.length) {
    if (text[i] === ' ') { hits.push(...part); part = []; start = ++i; continue; }
    const fits = w => text.startsWith(w.t, i) && !(digit(w.t.at(-1)) && digit(text[i + w.t.length])) && !(digit(w.t[0]) && digit(text[i - 1])), first = words.find(fits);
    if (first) { part.push(words.filter(w => w.t === first.t)); i += first.t.length; continue; }
    const n = /^\d+/.exec(text.slice(i)); if (n) { part.push([{ kind: 'number', value: Number(n[0]), t: n[0] }]); i += n[0].length; continue; }
    const end = text.indexOf(' ', i) < 0 ? text.length : text.indexOf(' ', i); rest.push(raw.slice(start, end)); part = []; i = end;
  }
  hits.push(...part);
  const found = { slot: new Set(), face: new Set(), grade: new Set() }, numbers = new Set(), known = new Set(faces.map(([id]) => Number(id))); let unsure = false;
  for (const same of hits) {
    const kindsHere = new Set(same.map(w => w.kind)); if (kindsHere.has('skip')) continue; if (kindsHere.size > 1) { unsure = true; continue; }
    if (same[0].kind !== 'number') { for (const w of same) found[w.kind].add(w.value); continue; }
    const n = same[0].value; if (n >= 1e5 && Math.floor(n / 1000) === Number(person) && known.has(n % 100)) { found.slot.add(Math.floor(n % 1000 / 100)); found.face.add(n % 100); } else if (known.has(n)) numbers.add(n); else rest.push(same[0].t);
  }
  /* 编号可能只是序号或日期：名称与编号并存时须指同一个表情；有认不出的词时编号不作数，另记在 number 里 */
  const loose = !found.face.size && rest.length > 0; if (!loose) for (const n of numbers) found.face.add(n);
  const only = set => set.size === 1 ? [...set][0] : set.size ? null : undefined, slot = only(found.slot), face = only(found.face), lost = slot === undefined ? rest.length > 0 : !outfits.some(([k]) => Number(k) === slot);
  return { slot: unsure || lost ? null : slot, face: unsure || face === undefined ? null : face, grade: only(found.grade), rest, number: loose ? only(numbers) ?? null : null };
}
window.StudentAgeCharacterImages = { kinds, path, select, companion, choose, isPicture, recognise };
})();
