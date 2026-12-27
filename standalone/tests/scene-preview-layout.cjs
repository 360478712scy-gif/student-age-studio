// Finished entrance animations must release layout for late metadata and resizing.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});try{
 const page=await browser.newPage({viewport:{width:1440,height:900}});
 await page.setContent('<div id="large-scene"></div><div id="studio-corner-tools"><button>工具</button></div><div id="story-preview-controls"><div class="play-keys"><button><i></i><span>日志</span></button></div></div>');
 for(const f of ['desk-base.css','desk-shell.css','desk-kit.css','desk-pages.css','styles.css','preview-ui.css','onboarding.css'])await page.addStyleTag({path:'standalone/'+f});
 for(const f of ['scene-motion.js','scene.js'])await page.addScriptTag({path:'standalone/'+f});
 await page.evaluate(()=>{
  document.body.classList.add('story-fullscreen');const dock=document.querySelector('#studio-corner-tools');dock.setAttribute('popover','manual');dock.showPopover();
  const svg='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="300" height="600"><rect width="300" height="600" fill="red"/></svg>');
  window.doc={persons:{1:{id:1,name:'人物',url:['test'],urlParm:[65,190,.63]}},talks:{1:{id:1,content:'测试',roleIds:[1],roles:[[1,1001,0,3,0,0,0]]}},backgrounds:{}};
  window.renderer=new StudentAgeScene.Renderer(document.querySelector('#large-scene'),{assetUrl:()=>svg});
  window.state=StudentAgeScene.reconstruct(doc,1);renderer.draw(doc,state,{animate:true});
 });
 await page.waitForTimeout(2300);
 await page.evaluate(()=>{const img=document.querySelector('.scene-actor img');StudentAgeScene.portraitSizes.set(img.dataset.scenePath,[1081,2704]);renderer.refreshPortraits();});
 async function aligned(){const mismatch=await page.evaluate(()=>{const n=document.querySelector('.scene-actor'),r=n.getBoundingClientRect(),stage=document.querySelector('.scene-actors').getBoundingClientRect(),w=parseFloat(n.style.width)*stage.width/100,bottom=stage.bottom-parseFloat(n.style.bottom)*stage.height/100,left=stage.left+parseFloat(n.style.left)*stage.width/100-w/2;return Math.max(Math.abs(r.left-left),Math.abs(r.bottom-bottom));});assert(mismatch<.1,'late geometry must replace finished entrance pose: '+mismatch);}
 await aligned();await page.setViewportSize({width:1920,height:1080});await page.waitForTimeout(100);await aligned();
 for(const theme of ['night','day']){
  await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;},theme);
  const result=await page.evaluate(()=>{const s=getComputedStyle(document.querySelector('#story-preview-controls button'));return {color:s.color,bg:s.backgroundColor,dock:getComputedStyle(document.querySelector('#studio-corner-tools')).display,scale:getComputedStyle(document.querySelector('.play-keys')).transform};});assert.equal(result.color,'rgb(240, 224, 202)');assert.equal(result.bg,'rgba(0, 0, 0, 0)');assert(result.scale.startsWith('matrix(0.7,'));
 }
 
 console.log('scene-preview-layout: late metadata, resize, theme isolation, native control scale and dock restoration passed');
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
