/* 属性增加时，图标从画面中间冒出来，再飞向游戏界面上对应的位置：智力、情商、体魄、精力、阅历、成就、亲密度有，其余没有。
   数量是数值的整数部分，最少一个，最多五十个，每 0.05 秒一个；先用一秒弹出来，再用半秒飞走。坐标以 2560×1440 为准 */
(() => {
'use strict';
const GOAL = { 智力: [149, 1240], 情商: [149, 1300], 体魄: [149, 1360], 精力: [1280, 54], 阅历: [400, 60], 成就: [520, 60], 亲密度: [640, 60] }, u = n => `calc(${Math.round(n * 100) / 100}px * var(--game-ui-scale))`;
/* rows 是效果；host 是放图标的那一层；store 取属性的名称和图标；unit(编号) 把“几份”换算成数值；rate 是快进的倍率 */
function fly(rows, { host, store, unit, rate = 1, sound }) {
  const list = []; for (const r of Array.isArray(rows) ? rows : []) { const [a, b, id, v] = r.map(Number); if (a !== 1 || b !== 1 && b !== 22) continue; const row = store.ref('PersonAttrCfg', id), name = Array.isArray(row?.name) ? row.name[0] : row?.name, value = b === 1 ? v : v * unit(id), sprite = Array.isArray(row?.sprite) ? row.sprite[0] : null; if (GOAL[name] && value > 0 && sprite !== null && sprite !== undefined) list.push({ name, sprite, n: Math.min(50, Math.max(1, Math.trunc(value))) }); }
  if (!list.length) return; let layer = host.querySelector(':scope>.play-fly'); if (!layer) { layer = document.createElement('div'); layer.className = 'play-fly'; host.append(layer); }
  for (const { name, sprite, n } of list) {
    sound?.(name === '精力' ? 42008 : 42007);
    for (let i = 0; i < n; i++) {
      const x = 1280 + Math.random() * 100 - 50, y = 720 + Math.random() * 100 - 50, [gx, gy] = GOAL[name], mid = (y + gy) / 2, end = Math.random() < .5 ? y : gy, bend = mid + (end - mid) * Math.random(), node = document.createElement('i'); node.innerHTML = window.StudentAgeNotes.icon(sprite); layer.append(node);
      const at = p => `translate(${u(x + (gx - x) * p - 25)},${u((1 - p) ** 2 * y + 2 * p * (1 - p) * bend + p * p * gy - 25)})`, frames = [{ transform: at(0) + ' scale(0)', offset: 0, easing: 'cubic-bezier(.333333,1.567193,.666667,1)' }, { transform: at(0) + ' scale(1)', offset: 2 / 3 }]; for (let k = 1; k <= 10; k++) frames.push({ transform: at(k / 10) + ' scale(1)', offset: 2 / 3 + k / 30 });
      const play = node.animate(frames, { duration: 1500 / rate, delay: i * 50 / rate, fill: 'both' }); play.finished.then(() => node.remove(), () => node.remove());
    }
  }
}
const clear = host => host?.querySelector(':scope>.play-fly')?.replaceChildren();
window.StudentAgeFly = { fly, clear, GOAL };
})();
