'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// The music of the editor in the real page: what the author last chose survives closing at once, and
// listening to something else pauses it without changing that choice.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');
const tone=hertz=>{const rate=8000,n=rate*30,b=Buffer.alloc(44+n*2);b.write('RIFF',0);b.writeUInt32LE(36+n*2,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);b.writeUInt32LE(rate,24);b.writeUInt32LE(rate*2,28);b.writeUInt16LE(2,32);b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(n*2,40);for(let i=0;i<n;i++)b.writeInt16LE(Math.round(400*Math.sin(i*hertz*6.28/rate)),44+i*2);return b.toString('base64');};
(async()=>{
 const server=await launch({EvtCfg:{},TalkCfg:{}}),preferences=async()=>(await server.api('editor-music')).preferences;let browser;
 const waitSaved=async expected=>{const end=Date.now()+5000*PACE;while(Date.now()<end){const value=await preferences();if(Object.entries(expected).every(([key,want])=>value[key]===want))return value;await new Promise(done=>setTimeout(done,25));}assert.fail('Saved preferences did not reach '+JSON.stringify(expected)+': '+JSON.stringify(await preferences()));};
 const errors=[],checks=[];let page;
 const open=async()=>{page=await browser.newPage({viewport:{width:1440,height:1000}});page.on('pageerror',error=>errors.push(error.message));
  // The player's own audio element is the first one the page creates without loading it.
  await page.addInitScript(()=>{const Native=window.Audio;window.Audio=class extends Native{constructor(...args){super(...args);window.music??=this;}};});
  await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());STUDIO_MUSIC_TOGGLE();});await page.waitForSelector('#editor-music .vinyl');};
 const playing=()=>page.waitForFunction(()=>!music.paused&&music.currentTime>0);
 const paused=()=>page.waitForFunction(()=>music.paused&&document.querySelector('#editor-music .vinyl').getAttribute('aria-label')==='播放');
 try{
  for(const hertz of [220,330])await server.api('editor-music',{fileName:hertz+'.wav',data:tone(hertz),trackId:'local'});await server.api('editor-music',{playing:true,volume:.35,collapsed:false,mode:'list'});
  browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),args:['--autoplay-policy=no-user-gesture-required']});
  await open();await playing();
  await page.locator('#editor-music .vinyl').click();if(process.env.CI)await page.waitForTimeout(300);await page.close();
  await waitSaved({playing:false});await open();await paused();checks.push('Manual pause survives closing before debounce and reopening');
  await page.locator('#editor-music [data-volume]').evaluate(input=>{input.value='0.18';input.dispatchEvent(new Event('input',{bubbles:true}));});if(process.env.CI)await page.waitForTimeout(300);await page.close();
  await waitSaved({playing:false,volume:.18});await open();await paused();assert.equal(await page.evaluate(()=>music.volume),.18);checks.push('Last volume survives immediate close and paused restart');
  await page.locator('#editor-music .vinyl').click();if(process.env.CI)await page.waitForTimeout(300);await page.close();await waitSaved({playing:true});await open();await playing();assert.equal(await page.evaluate(()=>music.volume),.18);checks.push('Manual play survives immediate close and resumes on startup');
  const position=await page.evaluate(()=>{window.releaseA=StudentAgeAudioFocus.hold();window.releaseB=StudentAgeAudioFocus.hold();return music.currentTime;});
  assert.equal(await page.evaluate(()=>music.paused),true);await page.evaluate(()=>releaseA());await page.waitForTimeout(PACE*250);assert.equal(await page.evaluate(()=>music.paused),true);
  await page.evaluate(()=>releaseB());await playing();assert((await page.evaluate(()=>music.currentTime))>=position);assert.equal((await preferences()).playing,true);checks.push('Overlapping previews resume from position without saving automatic pause');
  await page.evaluate(()=>window.releaseA=StudentAgeAudioFocus.hold());await page.close();await open();await playing();checks.push('Closing during automatic pause preserves playback intent');
  await page.evaluate(()=>window.releaseA=StudentAgeAudioFocus.hold());await page.locator('#editor-music .vinyl').click();await page.evaluate(()=>releaseA());await page.waitForTimeout(PACE*250);await paused();await waitSaved({playing:false});await page.close();await open();await paused();checks.push('Manual pause during preview cancels recovery and persists');
  await page.locator('#editor-music [data-music="next"]').click();await playing();await waitSaved({playing:true});checks.push('Manual track switch saves playback intent');
  await page.locator('#editor-music .vinyl').click();await waitSaved({playing:false});await page.locator('#editor-music [data-music="playlist"]').click();await page.locator('#editor-music [data-track="0"]').click();await playing();await waitSaved({playing:true});checks.push('Manual playlist selection saves playback intent');
  await page.evaluate(async()=>{window.audition=new Audio(music.src);StudentAgeAudioFocus.track(audition);await audition.play();});await page.waitForFunction(()=>music.paused);
  await page.evaluate(()=>audition.pause());await playing();assert.equal((await preferences()).playing,true);checks.push('Actual detached audio audition pauses then restores personal playback');
  
  assert.deepEqual(errors,[]);console.log('EDITOR_MUSIC_OK '+checks.join('; '));
 }finally{await browser?.close();await server.stop();}
})().catch(error=>{console.error(error);process.exitCode=1;});
