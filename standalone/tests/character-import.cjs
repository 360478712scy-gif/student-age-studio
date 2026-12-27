'use strict';
// The place a picture's file name stands for: outfit, stage of school and expression. Whatever is not certain stays open
// for the author, so a wrong place is the one mistake these cases look for. No screen and no server.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),root=path.join(__dirname,'..');
const window={};for(const file of ['expressions.js','character-images.js'])vm.runInNewContext(fs.readFileSync(path.join(root,file),'utf8'),{window});
const names=window.StudentAgeExpressions.names,I=window.StudentAgeCharacterImages,copy=v=>JSON.parse(JSON.stringify(v));
const words={outfits:[[0,'默认服装'],[1,'冬季校服'],[2,'服装 2'],[3,'校服（夏）'],[4,'大衣']],faces:[...names.map((n,i)=>[i,n]),[5,'心动'],[25,'大笑'],[26,'表情 26']],skip:['林小满','小满',''],person:1700001};
const read=(file,more={})=>{const {slot,face,grade,rest}=I.recognise(file,{...words,...more});return {slot,face,grade,rest:copy(rest)};},open=undefined;
// file name: [outfit, expression, stage, words nobody knows]; `open` is not mentioned, null has to be chosen.
const CASES={
 '高兴.png':[open,1,open],'3.png':[open,3,open],'03.PNG':[open,3,open],'０３.png':[open,3,open],'默认.webp':[open,0,open],'大笑.png':[open,25,open],'心动.jpg':[open,5,open],'喜欢.jpg':[open,5,open],'表情12.tga':[open,12,open],'表情 26.png':[open,26,open],'默认立绘.png':[open,0,open],
 '冬季校服_高兴.png':[1,1,open],'冬季校服-3.png':[1,3,open],'冬季校服高兴.png':[1,1,open],'冬季校服　高兴.png':[1,1,open],'冬季校服_默认.png':[1,0,open],'服装2_生气.png':[2,2,open],'服装 2 5.png':[2,5,open],'服装1高兴.png':[1,1,open],'校服（夏）_害羞.png':[3,4,open],'校服(夏)害羞.png':[3,4,open],'默认服装_高兴.png':[0,1,open],
 '林小满_高兴.png':[open,1,open],'小满高兴.png':[open,1,open],'林小满 小学 高兴.png':[open,1,0],'中学_冬季校服_高兴.png':[1,1,1],'高中-高兴.png':[open,1,1],'01_高兴.png':[open,1,open],'高兴 (1).png':[open,1,open],'1700001001.png':[0,1,open],'1700001103.png':[1,3,open],
 // A word counts only as a whole.
 '不高兴.png':[null,null,open,['不高兴']],'高兴呀.png':[null,null,open,['高兴呀']],'非常高兴_害羞.png':[null,4,open,['非常高兴']],'大衣柜_高兴.png':[null,1,open,['大衣柜']],'服装12.png':[null,null,open,['服装12']],
 // An outfit or an expression that is not there yet.
 '运动服_高兴.png':[null,1,open,['运动服']],'冬季校服_狂笑.png':[1,null,open,['狂笑']],'运动服_狂笑.png':[null,null,open,['运动服','狂笑']],'服装7_高兴.png':[null,1,open,['服装7']],
 // Two answers are none.
 '高兴_害羞.png':[open,null,open],'03_高兴.png':[open,null,open],'高兴 (2).png':[open,null,open],'1_3.png':[open,null,open],'冬季校服_大衣_高兴.png':[null,1,open],'小学_中学_高兴.png':[open,1,null],
 // Numbers that are no expression, and names that say nothing.
 '45.png':[null,null,open,['45']],'IMG_2034.png':[null,null,open,['IMG','2034']],'截图 2026-12-27.png':[null,null,open,['截图','2026','27']],'1700002001.png':[null,null,open,['1700002001']],'林小满.png':[open,null,open],'冬季校服.png':[1,null,open],'.png':[open,null,open],
};
for(const [file,[slot,face,grade,rest=[]]]of Object.entries(CASES))assert.deepEqual(read(file),{slot,face,grade,rest},file);
// A number beside an unknown word may as well be a date or a counter. It is handed over, and counts once the word is known.
assert.equal(I.recognise('运动服_3.png',words).number,3);assert.deepEqual(read('运动服_3.png'),{slot:null,face:null,grade:open,rest:['运动服']});assert.deepEqual(read('运动服_3.png',{outfits:[...words.outfits,[6,'运动服']]}),{slot:6,face:3,grade:open,rest:[]});assert.equal(I.recognise('运动服_3_4.png',words).number,null);
// Renamed and shared names: the same name on two expressions says nothing, a name that is only digits never hides a number.
assert.equal(read('心动.png',{faces:[[5,'心动'],[27,'心动']]}).face,null);assert.equal(read('5.png',{faces:[[5,'心动'],[27,'5']]}).face,5);
// An outfit that carries the name of an expression is not mistaken for it.
assert.deepEqual(read('高兴.png',{outfits:[[0,'默认服装'],[1,'高兴']]}),{slot:null,face:null,grade:open,rest:[]});
// Whatever the name is made of, an answer is always one of the known places.
const pieces=['高兴','害羞','默认','冬季校服','大衣','小学','中学','林小满','3','12','99','2034','运动服','不','呀','a','_','-',' ','（','）','.','·'];let seed=7;const random=n=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return Math.floor(seed/256)%n;},outfits=words.outfits.map(x=>x[0]),faces=new Set(words.faces.map(x=>x[0]));
for(let n=0;n<20000;n++){
 const parts=Array.from({length:1+random(5)},()=>pieces[random(pieces.length)]),file=parts.join('')+'.png',r=read(file);
 assert(r.slot==null||outfits.includes(r.slot),file);assert(r.face===null||faces.has(r.face),file);assert(r.grade==null||[0,1].includes(r.grade),file);
 if(r.rest.length&&r.slot===undefined)assert.fail(file+' keeps an unknown word and still takes the outfit for granted');
 if(r.rest.length&&typeof r.face==='number')assert(file.includes(names[r.face])||file.includes('心动'),file+' took a number beside an unknown word');
 if(typeof r.face==='number'){const name=names[r.face]||'';assert(file.includes(name)||file.includes('心动')||new RegExp('(^|\\D)0*'+r.face+'(\\D|$)').test(file),file+' became '+r.face);}
}
console.log('character-import: '+Object.keys(CASES).length+' file names, renamed and doubled names, 20000 made-up names without a wrong place');
