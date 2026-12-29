'use strict';
// 播放时的声音：四条声道、换曲、换场收音、环境声、人声、事件配乐，规则都照原版。
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),assert=require('node:assert/strict');
let clock=0,timers=[];const box={window:{},Date:{now:()=>clock},setInterval:(run,ms)=>{timers.push({run,ms,at:clock+ms});return timers.at(-1);},clearInterval:t=>{timers=timers.filter(x=>x!==t);},setTimeout,clearTimeout};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../scene-sound.js'),'utf8'),box);const {AudioPlayer}=box.window.StudentAgeSound;
const run=ms=>{for(const end=clock+ms;clock<end;){clock+=10;for(const t of [...timers])if(timers.includes(t)&&t.at<=clock){t.at+=t.ms;t.run();}}},near=(a,b,t='')=>assert(Math.abs(a-b)<.02,`${t} ${a} ≠ ${b}`);
function player(rows,{cues={},info={},scenes={100:{id:100},200:{id:200},300:{id:300,audio:30003},400:{id:400,audio:30012}},group=[],bad=[],volume=10}={}){
 clock=0;timers=[];const made=[],notes=[],p=new AudioPlayer({getCues:()=>cues,getRow:id=>rows[id],getScene:id=>scenes[id],getInfo:id=>info[id]||{type:id>40000||id<20&&id>10?2:1},getGroup:()=>group,getUrl:id=>id===30012||bad.includes(id)?null:'音/'+id,volume:()=>volume,onWarning:m=>notes.push(m),createAudio:url=>{const a={url,ended:false,paused:true,count:0,volume:1,loop:false,play(){this.count++;this.paused=false;return {catch(){}};},pause(){this.paused=true;}};made.push(a);return a;}});
 return {p,made,notes,go(...ids){for(const id of ids)p.enter(id);},now:()=>p.bgm?.url};
}
const line=(id,more={})=>({id,content:'一句',bg:0,audio:0,...more});let n=0;const says=(t,f)=>{f();n++;};

says('一段音乐从头放到尾，中间的句子不重播；编号 0 的范围不改变音乐',()=>{const cues={bgm:[{id:'a',audioId:7,talkIds:[1,2],volume:1},{id:'b',audioId:0,talkIds:[3]},{id:'c',audioId:7,talkIds:[4]},{id:'d',audioId:8,talkIds:[5]}]},s=player({1:line(1),2:line(2),3:line(3),4:line(4),5:line(5)},{cues});s.go(1);const first=s.p.bgm.audio;assert(first.loop);s.go(2,3,4);assert.equal(s.p.bgm.audio,first);assert.equal(first.count,1);s.go(5);assert(first.paused);assert.equal(s.now(),'音/8');assert.equal(s.made.length,2);});
says('新曲用一秒升到满；总音量与分类音量都算进去',()=>{const s=player({1:line(1,{audio:7})},{info:{7:{type:1,volume:.8}},volume:5});s.go(1);near(s.p.bgm.audio.volume,0);run(500);near(s.p.bgm.audio.volume,.8*.25*.5);run(600);near(s.p.bgm.audio.volume,.8*.25);});
says('音乐读不到时继续放上一首并说明',()=>{const s=player({1:line(1,{audio:7}),2:line(2,{audio:8})},{bad:[8]});s.go(1,2);assert.equal(s.now(),'音/7');assert(s.notes[0].includes('继续播放上一首'));});
says('没有指定声音的事件，从事件配乐里随机放，不循环，放完接下一首',()=>{const s=player({1:line(1),2:line(2)},{group:[2,3,4]});s.go(1);const a=s.p.bgm;assert.equal(a.key,'group');assert(!a.audio.loop);s.go(2);assert.equal(s.p.bgm,a);a.audio.onended();assert.notEqual(s.p.bgm,a);assert.equal(s.p.bgm.key,'group');});
says('第一句带音效或“结束后换音乐”时，不启动事件配乐',()=>{for(const audio of [41001,-1]){const s=player({1:line(1,{audio})},{group:[2]});s.go(1);assert.equal(s.p.bgm,null,String(audio));}});
says('换场的一句带声音时四条声道一起收掉，之后保持安静，直到指定新的音乐',()=>{const s=player({1:line(1,{bg:300,audio:7}),2:line(2,{bg:200,audio:41001}),3:line(3),4:line(4,{audio:7})});s.p.place(300);s.go(1);run(1100);const music=s.p.bgm.audio;s.p.hush(2);near(music.volume,.25,'立刻降到一半');run(260);assert(music.volume<.14);run(300);assert(music.paused);s.p.place(200);s.go(2);assert.equal(s.p.bgm,null);s.go(3);assert.equal(s.p.bgm,null);s.go(4);assert.equal(s.now(),'音/7');});
says('背景编号不存在时没有换场：带声音的一句也不停曲，之后换到真的背景才算',()=>{const s=player({1:line(1,{bg:100,audio:7}),2:line(2,{bg:999,audio:41001}),3:line(3,{bg:100,audio:41001}),4:line(4,{bg:200,audio:41001})});s.go(1,2,3);assert.equal(s.now(),'音/7');assert(!s.p.bgm.audio.paused);s.p.hush(4);s.go(4);assert.equal(s.p.bgm,null);});
says('换场的一句不带声音时，音乐不受影响',()=>{const s=player({1:line(1,{bg:100,audio:7}),2:line(2,{bg:200})});s.go(1);const a=s.p.bgm;s.p.hush(2);s.go(2);assert.equal(s.p.bgm,a);assert(!a.audio.paused);});
says('背景的环境声放一遍，不循环；没有环境声的背景让它停下，编号不存在时照旧',()=>{const s=player({});s.p.place(300);assert.equal(s.p.scene.url,'音/30003');assert(!s.p.scene.audio.loop);const a=s.p.scene;s.p.place(300);assert.equal(s.p.scene,a);s.p.place(400);assert.equal(s.p.scene,a);s.p.place(-1);assert.equal(s.p.scene,a);s.p.place(200);assert.equal(s.p.scene,null);assert(a.audio.paused);});
says('音效按素材自己的音量放，可以叠放；改过音量的按改过的放',()=>{const s=player({1:line(1,{audio:41001})},{info:{41001:{type:2,volume:.4},12:{type:2,volume:.9}},cues:{sfx:{1:[{audioId:12,volume:.3}]}}});s.go(1);assert.equal(s.p.sfx.length,2);near(s.p.sfx.find(v=>v.url==='音/12').audio.volume,.3*.5);near(s.p.sfx.find(v=>v.url==='音/41001').audio.volume,.4*.5);s.p.enter(1);assert.equal(s.p.sfx.length,2,'同一句重画时不重复');});
says('人声：升到一半为止；0 改音量，-1 停下',()=>{const s=player({1:line(1,{vocals:[36,.8]}),2:line(2,{vocals:[0,1]}),3:line(3,{vocals:[-1]})});s.go(1);run(700);const v=s.p.voice;near(v.audio.volume,.8*.5*.5);s.go(2);run(1100);near(v.audio.volume,.5);s.go(3);assert(v.audio.paused);assert.equal(s.p.voice,null);});
says('空白对话上的音乐不算',()=>{const s=player({1:line(1,{audio:7}),2:line(2,{content:' ',audio:8}),3:line(3)});s.p.prime([1,2]);s.p.enter(3,[1,2,3]);assert.equal(s.now(),'音/7');});
says('从中间开始预览时，接上前面该放的音乐',()=>{const rows={1:line(1,{audio:7}),2:line(2),3:line(3,{bg:200,audio:41001}),4:line(4)},s=player(rows);s.p.prime([1]);s.p.enter(2,[1,2]);assert.equal(s.now(),'音/7');const t=player(rows);t.p.prime([1,2,3]);t.p.enter(4,[1,2,3,4]);assert.equal(t.p.bgm,null,'换场时收掉的音乐不会回来');});
says('剧情放完：环境声停，音乐放到曲尾',()=>{const s=player({1:line(1,{audio:7,bg:300})});s.p.place(300);s.go(1);s.p.finale();assert.equal(s.p.scene,null);assert(!s.p.bgm.audio.paused);assert(!s.p.bgm.audio.loop);s.p.stop();assert.equal(s.p.bgm,null);assert.equal(timers.length,0);});
says('“恢复平时音乐”不停曲：放到剧情结束，随即换回季节配乐；后面又起曲时作废，与换场同句时曲目停下',()=>{
 const cues={bgm:[{id:'a',audioId:7,talkIds:[1,2,3],volume:1}]},end=(rows,more={cues})=>{const s=player(rows,more);s.go(1,2,3);const before=s.now();s.p.finale();return [before,s.now(),s.p.bgm?.audio.loop];};
 assert.deepEqual(end({1:line(1),2:line(2),3:line(3,{audio:-1})}),['音/7','音/2',false]);assert.deepEqual(end({1:line(1),2:line(2,{audio:-1}),3:line(3)}),['音/7','音/2',false],'范围里后面的句子不起曲，不影响');
 assert.deepEqual(end({1:line(1),2:line(2),3:line(3)}),['音/7','音/7',false]);assert.deepEqual(end({1:line(1,{audio:7}),2:line(2,{audio:-1}),3:line(3,{audio:8})},{}),['音/8','音/8',false]);
 const s=player({1:line(1,{bg:100}),2:line(2,{bg:200,audio:-1}),3:line(3,{bg:200,audio:-1})},{cues:{bgm:[{id:'a',audioId:7,talkIds:[1,2],volume:1}]}});s.go(1);s.p.hush(2);s.go(2);assert.equal(s.p.bgm,null);
});
says('调音量立即生效',()=>{let v=10;const s=player({1:line(1,{audio:7})});s.p.options.volume=()=>v;s.go(1);run(1100);near(s.p.bgm.audio.volume,.5);v=2;s.p.retune();near(s.p.bgm.audio.volume,.1);});
console.log(`BGM_PLAYBACK_OK ${n} 条`);
