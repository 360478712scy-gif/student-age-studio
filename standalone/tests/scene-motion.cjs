'use strict';
// 人物动作的时间线：每个数都按原版用的补间公式算，允许误差千分之一。
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const box={window:{},setTimeout,clearTimeout};vm.runInNewContext(['scene-motion.js','scene.js'].map(f=>fs.readFileSync(path.join(__dirname,'../'+f),'utf8')).join('\n'),box);
const M=box.window.StudentAgeMotion,Scene=box.window.StudentAgeScene,near=(a,b,d=1e-3,t='')=>assert(Math.abs(a-b)<=d,`${t} ${a} ≠ ${b}`);
let n=0;const says=(text,fn)=>{fn();n++;};
const at=(track,...times)=>{const p=M.player(track,()=>.5);return times.map(t=>p.advance(t));};

says('移动按先快后慢的曲线走完',()=>{const [a,b,c]=at({start:{x:-1780,y:0},steps:[{at:0,dur:.4,to:{x:-800,y:0}}]},.1,.2,.4);near(a.x,-1780+980*.4375);near(b.x,-1780+980*.75);near(c.x,-800);});
says('有延迟的一段到时才记起点；后开始的盖过先开始的',()=>{const t={start:{x:0},steps:[{at:0,dur:1,to:{x:100}},{at:.5,dur:.2,to:{x:0}}]},[a,b,c]=at(t,.5,.7,1);near(a.x,75);near(b.x,0);near(c.x,100,1e-3,'第二段结束后第一段继续');});
says('点头向下，一次的最低点在 0.117 秒，做完回到原位',()=>{const t={start:{},steps:[{at:0,dur:.4,jump:{count:1,power:4}}]};near(at(t,.4*(1-Math.SQRT1_2))[0].oy,-40,.05);near(at(t,.4)[0].oy,0);assert(at(t,.05)[0].oy<0);assert(Math.min(...[...Array(41).keys()].map(i=>at({start:{},steps:[{at:0,dur:.4,jump:{count:3,power:1}}]},i/100)[0].oy))>=-10.001);});
says('抖动 0.4 秒分四段，越来越慢、越来越轻，最后归位',()=>{const p=M.shakePath(.4,100,10,90,()=>.5);assert.equal(p.length,4);p.forEach((s,i)=>near(s.dur,[.04,.08,.12,.16][i]));near(Math.hypot(p[0].x,p[0].y),100);near(Math.hypot(p[1].x,p[1].y),75);near(Math.hypot(p[2].x,p[2].y),50);near(p[3].x,0);assert.equal(M.shakePath(.05).length,2);});
says('气泡弹出会先冲过头再回来',()=>{const v=[.1,.2,.3,.4,.5].map(t=>at({start:{bub:0},steps:[{at:0,dur:.5,ease:'back',to:{bub:1}}]},t)[0].bub);assert(Math.max(...v)>1.05);near(v[4],1);});
says('转身 0.05 秒完成；同时放大会把横向拉回来',()=>{near(M.end({start:{sx:1,sy:1},steps:[{at:0,dur:.05,to:{sx:-1}}]}).sx,-1);const e=M.end({start:{sx:1,sy:1},steps:[{at:0,dur:.05,to:{sx:-1}},{at:0,dur:.4,to:{sx:1.1,sy:1.1}}]});near(e.sx,1.1);});
says('终点只在各段的起止时刻求值，与逐帧推进一致',()=>{const t={start:{x:0,y:0,alpha:0},steps:[{at:.3,dur:.4,to:{x:300,y:10}},{at:0,dur:.8,to:{x:50,y:0}},{at:.1,dur:.15,ease:'linear',to:{alpha:1}}]},f=M.frames(t).frames.at(-1),e=M.end(t);near(e.x,f.x);near(e.y,f.y);near(e.alpha,1);});
says('附带的抖动不拖住翻页',()=>{const t={start:{},steps:[{at:0,dur:.4,to:{x:1}},{at:0,dur:2,shake:100,after:true}]};near(M.length(t),.4);near(M.total(t),2);});

const doc={persons:{3:{id:3,name:'图片人物',url2:['a']},4:{id:4,name:'模型人物',l2d2:['m']}},backgrounds:{100:{id:100,url:'bg'}},faces:{},cgs:{},talks:{},events:{},options:{},branchFolders:{}},json=v=>JSON.parse(JSON.stringify(v));
says('图片人物的明暗有过渡，Live2D 人物立即变',()=>{let s=Scene.apply(doc,Scene.blank(),{id:1,bg:100,roleIds:[3],roles:[[3,1002,1,1],[4,1002,1,2]]});s=Scene.apply(doc,s,{id:2,roleIds:[4]});assert(s.acts[3].steps.some(x=>x.to?.tone===.3&&x.dur===.4));assert.equal(s.acts[3].start.tone,1);assert(!s.acts[4].steps.some(x=>'tone' in (x.to||{})));assert.equal(s.acts[4].start.tone,1);});
says('气泡从写着它的一行开始；同一人后面没写延迟的行会把它提前',()=>{const s=Scene.apply(doc,Scene.blank(),{id:1,bg:100,roleIds:[3],roles:[[3,1002,1,1],[3,3009,5,1.5],[3,3000,2]]}),b=json(s.acts[3].steps.filter(x=>x.to?.bub).map(x=>x.at));assert.deepEqual(b,[1.5,0]);});
says('同一句里才转身时，气泡跟着镜像；已经转过身的不会',()=>{let s=Scene.apply(doc,Scene.blank(),{id:1,bg:100,roleIds:[3],roles:[[3,1002,1,1],[3,3005],[3,3009,1]]});assert.equal(s.roles[3].emojiMirror,true);s=Scene.apply(doc,s,{id:2,roleIds:[3],roles:[[3,3009,1]]});assert.equal(s.roles[3].emojiMirror,false);});
says('移动附带的抖动在移动开始时发作；说话的人抖动时对话框一起抖',()=>{const s=Scene.apply(doc,Scene.blank(),{id:1,bg:100,roleIds:[3],roles:[[3,1001,1,1,.2,1,.6],[4,1002,1,2]]}),k=json(s.acts[3].steps.filter(x=>x.shake));assert.deepEqual(k,[{at:.2,dur:.6,shake:100,after:true}]);assert.equal(s.boxShakes.length,1);assert.equal(Scene.castLength(s).toFixed(2),'0.60');});
says('从画面外登场的起点不受转身影响；特写从原大小放大到两倍',()=>{const s=Scene.apply(doc,Scene.blank(),{id:1,bg:100,roleIds:[3],roles:[[3,1001,-1,2,0],[3,3007]]});assert.equal(s.positionTracks[3].steps[0].x,1780);assert.equal(s.roles[3].scale,2);assert.equal(s.acts[3].start.sy,1);assert(s.acts[3].steps.some(x=>x.to?.sy===2&&x.dur===.4));});
says('退场时缩放回到原大小；空出的位置马上能用',()=>{let s=Scene.apply(doc,Scene.blank(),{id:1,bg:100,roleIds:[3],roles:[[3,1002,1,1],[3,3003,1]]});assert.equal(Math.round(s.roles[3].scale*10),11);s=Scene.apply(doc,s,{id:2,roleIds:[4],roles:[[3,2001,0],[4,1002,1,1]]});assert.equal(s.roles[3].scale,1);assert(s.roles[3].x<-1800);assert.equal(s.roles[4].x,-800);});
says('拖动人物时，补上的移动总在这个人最后一段动作结束时到位',()=>{
 for(const [name,rows]of Object.entries({'没有延迟':[[3,1001,1,1,0]],'延迟登场':[[3,1001,1,1,.2]],'登场后还有慢移动':[[3,1001,1,1,0],[3,3004,100,.6,0,.8]],'移动写在登场之前':[[3,1002,1,1,1],[3,3004,50,.1,0,.3]],'两人同侧':[[3,1001,1,1,.2],[4,1001,1,1,0]],'跳动和转身在后':[[3,1001,1,2,.3],[3,3001,2,.5,3],[3,3005,.4]]})){
  const row={id:2,bg:100,roleIds:[3],roles:rows},play=c=>Scene.apply(doc,Scene.blank(),{...row,roles:c}),r=play(rows).roles[3],end=play(Scene.planSceneDrag(row,play(rows),3,{x:r.x-120,y:r.y+35},play)).roles[3];near(end.x,r.x-120,.1,name);near(end.y,r.y+35,.1,name);
 }});
console.log(`SCENE_MOTION_OK ${n} 条`);
