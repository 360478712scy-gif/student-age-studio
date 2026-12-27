const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict');
(async()=>{const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});try{
 const page=await browser.newPage({viewport:{width:1280,height:720}});
 await page.setContent('<div id="large-scene" style="width:1200px;height:650px"></div>');
 for(const f of ['styles.css','preview-ui.css'])await page.addStyleTag({path:'standalone/'+f});
 for(const f of ['preview-text.js','scene-motion.js','scene.js'])await page.addScriptTag({path:'standalone/'+f});
 const result=await page.evaluate(()=>{
  const content='<color=#ff0000><b>荀彧</b></color> <size=150%><i>字号</i></size><u>下划线</u><s>删除线</s><br><noparse><b>原文</b></noparse><img src=x onerror="window.injected=1">';
  const doc={persons:{},talks:{1:{id:1,content,roleIds:[],roles:[]},2:{id:2,content:'普通文字',roleIds:[],roles:[]}},backgrounds:{}};
  const renderer=new StudentAgeScene.Renderer(document.querySelector('#large-scene'),{canEditDialogue:()=>true});
  renderer.draw(doc,StudentAgeScene.reconstruct(doc,1));
  const p=document.querySelector('.scene-dialogue p'),spans=[...p.querySelectorAll('span')];
  const result={text:p.textContent,red:spans.some(s=>getComputedStyle(s).color==='rgb(255, 0, 0)'),bold:spans.some(s=>parseFloat(getComputedStyle(s).webkitTextStrokeWidth)>0),italic:spans.some(s=>getComputedStyle(s).fontStyle==='italic'),lines:p.querySelectorAll('.tx-l').length,unsafe:p.querySelectorAll('img,script').length};
  renderer.draw(doc,StudentAgeScene.reconstruct(doc,1),{edit:true});result.raw=document.querySelector('textarea').value;result.editSpans=p.children.length;
  renderer.draw(doc,StudentAgeScene.reconstruct(doc,2));result.next=p.textContent;result.nextSpans=p.querySelectorAll('.tx-l>span').length;result.nextLines=p.children.length;
  renderer.dispose();return {...result,content};
 });
 assert(result.red&&result.bold&&result.italic);assert.equal(result.lines,2);assert.equal(result.unsafe,0);assert(result.text.includes('<b>原文</b>'));assert.equal(result.raw,result.content);assert.equal(result.editSpans,0);assert.equal(result.next,'普通文字');assert.equal(result.nextSpans,1);assert.equal(result.nextLines,1);
 // 排版规则：字宽用固定的一套，和装了哪些字体无关
 const rows=await page.evaluate(()=>{
  const T=StudentAgePreviewText,sans="'StudentAge sans'",serif="'StudentAge CG body','StudentAge serif'",wide=ch=>ch.codePointAt(0)<128?.5:1,talk={font:sans,size:40,width:1260,lines:3,gap:.8,wide},cg={font:serif,size:50,width:1000,lines:0,gap:.437,wide},log={font:sans,size:30,width:1150,lines:0,gap:.7,wide};
  const lines=(text,spec)=>T.layout(T.parse(text),spec).map(r=>r.chars.map(c=>c.ch).join('')),bases=(text,spec)=>T.layout(T.parse(text),spec).map(r=>Math.round(r.base*10)/10);
  const note=T.fit(T.parse('字'.repeat(200)),{width:454,wide,face:{up:.9,down:.3,line:1.3}},{height:408}),word=T.fit(T.parse('a'.repeat(30)),{width:454,wide,face:{up:.9,down:.3,line:1.3}},{height:408});
  return {plain:bases('一\n二\n三',talk),big:bases('<size=60>一\n二</size>',talk),small:bases('<size=30>一\n二</size>',talk),mixed:bases('一<size=60>大</size>\n<size=20>小</size>',talk),log:bases('一\n二',log),cg:bases('一\n<size=70>大</size>',cg),
   wideSpace:lines('一'.repeat(31)+'。\u3000二',{...talk,lines:0}),firm:lines('一'.repeat(29)+'ab\u00a0cd',{...talk,lines:0}),lead:lines('一'.repeat(31)+'“二”',{...talk,lines:0}),
   cut:lines('一\n二\n三\n四',talk),tall:lines('<size=60>一\n二\n三</size>',talk),short:lines('<size=20>一\n二\n三\n四</size>',talk).length,end:lines('一\n',talk),note:[note.size,Math.round(note.rows.reach*100)/100<=408],word:word.size};
 });
 assert.deepEqual(rows.plain,[35.2,107.2,179.2]);assert.deepEqual(rows.big,[52.8,144.8],'the gap between lines follows the base size, not the size tag');assert.deepEqual(rows.small,[26.4,88.4]);assert.deepEqual(rows.mixed,[52.8,109.6]);assert.deepEqual(rows.log,[26.4,77.4]);assert.deepEqual(rows.cg,[57.6,152.4]);
 assert.deepEqual(rows.wideSpace,['一'.repeat(30),'一。\u3000二']);assert.deepEqual(rows.firm,['一'.repeat(29),'ab\u00a0cd']);assert.equal(rows.lead[1][0],'“');
 assert.deepEqual(rows.cut,['一','二','三…']);assert.deepEqual(rows.tall,['一','二…'],'larger text runs out of height earlier');assert.equal(rows.short,4);assert.deepEqual(rows.end,['一']);assert(rows.note[0]<50&&rows.note[0]>18&&rows.note[1]);assert.equal(rows.word,30.25);
 // 标点占满一格：选项、名牌等都从外框继承，font 简写不会把它还原
 const look=await page.evaluate(()=>{const renderer=new StudentAgeScene.Renderer(document.querySelector('#large-scene'),{});renderer.draw({persons:{},talks:{1:{id:1,content:'文字',roleIds:[-1],roles:[]}},backgrounds:{}},StudentAgeScene.reconstruct({persons:{},talks:{1:{id:1,content:'文字',roleIds:[-1],roles:[]}},backgrounds:{}},1));renderer.showOptions([{text:'“好吗？”。」',tips:[]}]);const out=['.opt-t>span','.scene-speaker-name strong','.tx-l'].map(s=>{const c=getComputedStyle(document.querySelector(s));return [c.fontKerning,c.fontFeatureSettings,c.textSpacingTrim];});renderer.dispose();return out;});
 for(const [kerning,features,trim]of look){assert.equal(kerning,'none');assert.match(features,/"kern" 0/);if(trim!==undefined)assert.equal(trim,'space-all');}
 console.log('preview-text: native formatting, line rules, safe literal fallback, edit isolation and next-line cleanup passed');
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exit(1);});
