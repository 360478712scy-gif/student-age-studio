'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// 动态立绘：画出来的颜色、剪贴与正片叠底，眨眼与摆动，换表情、换服装、换图片时画面不断，看不见时停下，画不了时退回静态图。
// 人物由 portrait_sample.py 现做，不需要游戏，也不需要 Live2D 运行库。
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright'), assert = require('node:assert/strict'), { execFileSync } = require('node:child_process'), fs = require('node:fs'), http = require('node:http'), os = require('node:os'), path = require('node:path');
const root = path.join(__dirname, '..'), temp = fs.mkdtempSync(path.join(os.tmpdir(), 'live-portrait-')), pack = path.join(temp, 'pack.png');
const row = JSON.parse(execFileSync(process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3'), ['-B', path.join(__dirname, 'portrait_sample.py'), pack, '.5'], { encoding: 'utf8' }).trim().split('\n').pop());
const server = http.createServer((q, s) => {
  const url = new URL(q.url, 'http://x'), asset = url.searchParams.get('path'); if (url.pathname === '/') { s.setHeader('content-type', 'text/html; charset=utf-8'); return s.end('<!doctype html><body style="margin:0;background:#fff"><div id="stage" style="width:1280px;height:720px"></div>'); }
  if (asset) { if (/broken/.test(q.url)) { s.statusCode = 404; return s.end(); } if (asset.endsWith('-1000.png')) return s.end(fs.readFileSync(pack)); s.setHeader('content-type', 'image/svg+xml'); return s.end('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="520"><rect width="300" height="520" fill="#f0f"/></svg>'); }
  const file = path.join(root, path.basename(url.pathname)); if (!fs.existsSync(file)) { s.statusCode = 404; return s.end(); } s.setHeader('content-type', file.endsWith('.css') ? 'text/css' : 'text/javascript'); s.end(fs.readFileSync(file));
});
let n = 0; const says = async (text, run) => { try { await run(); n++; } catch (error) { error.message = text + '：' + error.message; throw error; } };

(async () => {
  await new Promise(done => server.listen(0, '127.0.0.1', done)); const browser = await chromium.launch({ headless: true, args: ['--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'], ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });
  try {
    const open = async (before = () => {}) => {
      const page = await browser.newPage({ viewport: { width: 1280, height: 720 } }), errors = []; page.on('pageerror', e => errors.push(e.message)); await page.addInitScript(() => { window.STUDIO_LIVE_SOFTWARE = true; }); await page.addInitScript(before); await page.goto(`http://127.0.0.1:${server.address().port}/`);
      for (const f of ['styles.css', 'live-portrait.css']) await page.addStyleTag({ url: '/' + f }); await page.addStyleTag({ content: '#stage,.scene-backdrop{background:#fff!important}.scene-dialogue,.scene-guides{display:none!important}' }); for (const f of ['scene-motion.js', 'live-portrait.js', 'scene.js']) await page.addScriptTag({ url: '/' + f });
      await page.evaluate(row => {
        const S = StudentAgeScene, frame = (stamp, view = row.view) => ({ bounds: [-.3, -.6, .6, 1.04], model: 'sample', motion: { path: 'portrait-cache/1-0-0-1000.png', view, stamp } }); for (const [key, stamp] of [['1-0-0', 'a'], ['1-0-1', 'b'], ['1-0-7', 'broken']]) S.portraitFrames.set(key, frame(stamp)); S.portraitFrames.set('1-0-9', { bounds: [-.3, -.6, .6, 1.04], model: 'sample' });
        window.doc = { persons: { 1: { id: 1, name: '模型', l2d: ['sample'], l2dParm: [[1000, 0, 700, 0]] } }, talks: { 1: { id: 1, content: '台词', roleIds: [1], roles: [[1, 1002, 1, 2, 0]] } }, backgrounds: {} };
        window.stage = new S.Renderer(document.querySelector('#stage'), { assetUrl: p => '/asset?path=' + encodeURIComponent(p), grade: () => 0 }); window.state = S.reconstruct(doc, 1, { grade: 0 }); window.look = (change = {}, options = { edit: true }) => { Object.assign(state.roles[1], change); stage.draw(doc, state, options); }; window.node = () => stage.actors.get(1);
        /* 模型坐标 → 屏幕上的一点 */
        window.spot = (x, y) => { const b = node().firstElementChild.getBoundingClientRect(); return [b.x + (x + .3) / .6 * b.width, b.bottom - (y + .6) / 1.04 * b.height]; };
      }, row);
      const read = async (...points) => { const shot = await page.screenshot(), places = await page.evaluate(list => list.map(p => spot(...p)), points); return page.evaluate(async ([data, places]) => { const im = await createImageBitmap(await (await fetch(data)).blob()), c = new OffscreenCanvas(im.width, im.height).getContext('2d'); c.drawImage(im, 0, 0); return places.map(([x, y]) => [...c.getImageData(Math.round(x), Math.round(y), 1, 1).data].slice(0, 3)); }, ['data:image/png;base64,' + shot.toString('base64'), places]); };
      return { page, errors, read, shown: () => page.waitForFunction(() => StudentAgeLive.stats().shown === 1, null, { timeout: 15000 }) };
    };
    const near = (a, b, d = 14) => a.every((v, i) => Math.abs(v - b[i]) <= d), BLUE = [40, 80, 200], RED = [220, 30, 30], WHITE = [250, 250, 250], YELLOW = [240, 210, 40];

    const { page, errors, read, shown } = await open(); await page.emulateMedia({ reducedMotion: 'reduce' }); await page.evaluate(() => look()); await shown(); await page.waitForTimeout(120); for (let i = 0; i < PACE * 20 && (await read([.15, .3]))[0].slice(0, 3).every(v => v > 250); i++) await page.waitForTimeout(100);
    await says('静止时的颜色、先后、剪贴与正片叠底', async () => {
      const [body, iris, white, above, shade, beside, away] = await read([.15, .3], [0, .15], [.08, .15], [0, .225], [0, -.45], [-.25, -.45], [-.25, .3]);
      assert(near(body, BLUE), '身体 ' + body); assert(near(iris, RED), '虹膜 ' + iris); assert(near(white, WHITE), '眼白 ' + white); assert(near(above, BLUE), '虹膜超出眼白的部分不画 ' + above); assert(near(shade, [20, 40, 100]), '正片叠底 ' + shade); assert(near(beside, [128, 128, 128]), '落在人物以外的阴影也使背景变暗 ' + beside); assert(near(away, [255, 255, 255]), '空处透明 ' + away);
      assert(await page.evaluate(() => node().firstElementChild.classList.contains('moving') && getComputedStyle(node().querySelector('img')).opacity === '0'), '静态图收起');
    });
    await says('减弱动态效果时停在原位，恢复后开始活动', async () => { const count = () => page.evaluate(async () => (await StudentAgeLive.count()).reduce((s, v) => s + v.frames, 0)), a = await count(); await page.waitForTimeout(400); assert.equal(await count(), a); await page.emulateMedia({ reducedMotion: 'no-preference' }); await page.waitForTimeout(600); assert(await count() > a + 5); });
    await says('眨眼时虹膜消失，随后睁开；头发随之摆动', async () => {
      let shut = false, open_ = false; const hair = new Set(), t = Date.now(); while (Date.now() - t < 9000 && !(shut && open_ && hair.size > 1)) { const [iris, ...edge] = await read([0, .16], ...[-6, -4, -2, 0, 2, 4, 6].map(k => [.25 + k / 1000 * 4, 0])); if (near(iris, RED, 40)) open_ ||= shut; else shut = true; hair.add(edge.findIndex(c => near(c, [30, 160, 60], 60))); } assert(shut, '没有眨眼'); assert(open_, '没有睁开'); assert(hair.size > 1, '头发没有摆动');
    });
    await says('换表情立即生效，画布不换，新的静态图装入时画布留在原处', async () => { await page.evaluate(() => { window.kept = node().querySelector('canvas'); look({ face: 3 }); }); await page.waitForTimeout(250); const [mouth, eye] = await read([0, -.075], [0, .15]); assert(near(mouth, YELLOW), '嘴 ' + mouth); assert(near(eye, BLUE), '眼睛 ' + eye); assert(await page.evaluate(() => node().querySelector('canvas') === kept && node().querySelector('img').dataset.scenePath.endsWith('-3.png'))); });
    await says('换服装时先画好再换，中间没有一帧空白，动作接着往下走', async () => {
      const before = await page.evaluate(async () => (await StudentAgeLive.count())[0].time); await page.evaluate(() => { window.gaps = 0; const watch = () => { const list = [...node().querySelectorAll('canvas')], shown = list.some(c => c.style.opacity === '1') || getComputedStyle(node().querySelector('img')).opacity === '1'; if (!shown) gaps++; if (!window.enough) requestAnimationFrame(watch); }; watch(); look({ cloth: 1, face: 0 }); });
      await page.waitForFunction(() => node().live.now?.key === '1-0-1', null, { timeout: 15000 }); await page.waitForTimeout(120); const after = await page.evaluate(async () => { window.enough = true; return { gaps, canvases: node().querySelectorAll('canvas').length, time: (await StudentAgeLive.count()).find(v => v.role === '1').time }; }); assert.equal(after.gaps, 0); assert.equal(after.canvases, 1); assert(after.time >= before, '没有从头开始');
    });
    await says('没有备好的服装：静态图换上之前保留原来的样子，换上之后显示静态图', async () => { await page.evaluate(() => look({ cloth: 9 })); await page.waitForFunction(() => !node().live.now && node().querySelector('img').dataset.scenePath.includes('1-0-9')); assert.equal(await page.evaluate(() => getComputedStyle(node().querySelector('img')).opacity), '1'); });
    await says('数据读不了时留在静态图，不反复尝试', async () => { await page.evaluate(() => look({ cloth: 7 })); await page.waitForFunction(() => !node().live.next); await page.evaluate(() => look({ face: 3 })); assert(await page.evaluate(() => !node().live.next && !node().live.now)); });
    await says('还没备好就又换了一套：先前那一份不再出现', async () => { await page.evaluate(() => { look({ cloth: 0 }); look({ cloth: 9 }); }); await page.waitForTimeout(700); assert(await page.evaluate(() => !node().live.now && !node().live.next)); });
    await says('退场后画布留用，再次登场用同一块', async () => { await page.evaluate(() => look({ cloth: 0, face: 0 })); await shown(); await page.evaluate(() => { window.kept = node().querySelector('canvas'); state.roles[1].visible = false; stage.draw(doc, state, { edit: true }); }); await page.waitForFunction(() => StudentAgeLive.stats().spare > 0 && !StudentAgeLive.stats().shown); await page.evaluate(() => { state.roles[1].visible = true; look(); }); await shown(); assert(await page.evaluate(() => node().querySelector('canvas') === kept)); });
    await says('淡入淡出逐层进行，重叠的图层透得出来；舞台重画后恢复', async () => {
      await page.emulateMedia({ reducedMotion: 'reduce' }); assert(await page.evaluate(() => StudentAgeLive.fade(node(), { frames: [{ t: 0, alpha: .5 }, { t: 900, alpha: .5 }] }))); await page.waitForTimeout(150); const over = (a, b) => a.map((v, i) => (v + b[i]) / 2), body = over(BLUE, [255, 255, 255]), [skin, iris] = await read([.15, .3], [0, .16]);
      assert(near(skin, body), '身体 ' + skin); assert(near(iris, over(RED, over(WHITE, body))), '眼睛处看得到下面的图层 ' + iris); await page.evaluate(() => look()); await page.waitForTimeout(150); assert(near((await read([.15, .3]))[0], BLUE)); await page.emulateMedia({ reducedMotion: 'no-preference' });
    });
    await says('播放时登场：由画布淡入，静态图不先露出来', async () => {
      await page.evaluate(() => { state.roles[1].visible = false; stage.draw(doc, state, { edit: true }); }); await page.waitForFunction(() => StudentAgeLive.stats().spare > 0); const seen = await page.evaluate(() => new Promise(done => { Object.assign(state.roles[1], { visible: true }); stage.draw(doc, state, { animate: true, fromState: null }); let flashes = 0, t = performance.now(); const watch = () => { const img = node().querySelector('img'), own = node().live; if (img && getComputedStyle(img).opacity === '1' && own.fading) flashes++; performance.now() - t < 600 ? requestAnimationFrame(watch) : done({ flashes, fading: !!own.fading, shown: !!own.now }); }; watch(); })); assert.deepEqual(seen, { flashes: 0, fading: true, shown: true }); await page.evaluate(() => look());
    });
    await says('被盖住时停下，露出来继续', async () => { const count = () => page.evaluate(async () => (await StudentAgeLive.count()).find(v => v.role === '1').frames); await page.evaluate(() => stage.actorLayer.classList.add('covered')); await page.waitForTimeout(700); const a = await count(); await page.waitForTimeout(400); assert.equal(await count(), a); await page.evaluate(() => stage.actorLayer.classList.remove('covered')); await page.waitForTimeout(900); assert(await count() > a + 5); });
    await says('舞台收掉后不留下正在画的画布', async () => { await page.evaluate(() => stage.dispose()); await page.waitForFunction(() => StudentAgeLive.stats().shown === 0); }); assert.deepEqual(errors, []); await page.close();

    await says('不支持时照旧显示静态图与呼吸', async () => { const old = await open(() => { delete window.OffscreenCanvas; }); await old.page.evaluate(() => look({}, { edit: false, animate: true })); await old.page.waitForFunction(() => node()?.breath && node().querySelector('img')); assert.deepEqual(await old.page.evaluate(() => [StudentAgeLive.stats().dead, getComputedStyle(node().querySelector('img')).opacity, node().querySelectorAll('canvas').length]), [true, '1', 0]); assert.deepEqual(old.errors, []); });
    console.log(`LIVE_PORTRAIT_OK ${n} 条`);
  } finally { await browser.close(); server.close(); fs.rmSync(temp, { recursive: true, force: true }); }
})().catch(error => { console.error(error); process.exit(1); });
