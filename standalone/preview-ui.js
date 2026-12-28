'use strict';
// Native sprite slices, colours and fonts come from the user's installed game.
window.StudentAgePreviewUI=(()=>{
 let pending=null;
 const scale=()=>document.documentElement.style.setProperty('--game-ui-scale',Math.min(innerWidth/2560,innerHeight/1440));
 scale();addEventListener('resize',scale);
 /* 字体是读好以后才加进来的，浏览器不会再通知：说一声，已经排好的文字按新的字宽重排 */
 const settled=()=>{window.StudentAgePreviewText?.measure.clear();document.fonts.dispatchEvent?.(new Event('loadingdone'));};
 async function load(){
  if(pending)return pending;
  window.STUDIO_CACHE_TASKS?.update('preview-ui','准备原版预览素材',0);
  pending=(async()=>{
   const response=await fetch('/api/preview-ui',{headers:{'X-Studio-Token':window.STUDIO_TOKEN}});if(!response.ok)throw Error('原版预览界面资源未能读取');const data=await response.json(),root=document.documentElement;
   const url=name=>'/api/preview-ui?resource='+encodeURIComponent(name)+'&token='+encodeURIComponent(window.STUDIO_TOKEN),pictures=data.files.filter(n=>n.endsWith('.png')&&!n.startsWith('paper'));
   for(const name of pictures)root.style.setProperty('--game-'+name.slice(0,-4),`url("${url(name)}")`);
   for(const [gender,colors] of Object.entries(data.colors))for(const [i,part] of ['paper','text','name','name-text'].entries())root.style.setProperty(`--game-${gender}-${part}`,colors[i]);
   // 每一组图片自己齐了就换上，不等字体和用不到的图。桌面、纸条和文字图标很大，用到时才读
   const loaded=new Set(),groups={
    'game-ui-ready':['male','female','neutral'].map(g=>'dialogue-'+g+'.png'),
    'game-history-ready':['aside.png',...['male','female','neutral'].flatMap(g=>['history','history-name'].map(k=>k+'-'+g+'.png'))],
    'game-controls-ready':['key-shape','key-tab','key-shift','key-ctrl','key-esc'].map(k=>k+'.png'),
    'game-extra-ready':['side-tips','clock','desc','tag','item-box','close','close-hover','close-press'].map(k=>k+'.png')
   },late=/^(desk|icons|msg-|cursor|key-bg|name-)/;
   const ready=name=>{loaded.add(name);for(const [flag,names] of Object.entries(groups))if(names.every(n=>loaded.has(n)))root.classList.add(flag);};
   const decoded=await Promise.allSettled(pictures.filter(n=>!late.test(n)).map(name=>new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>{ready(name);resolve(name);};img.onerror=()=>reject(Error('原版预览贴图读取失败：'+name));img.src=url(name);})));
   const missing=decoded.filter(r=>r.status==='rejected').map(r=>String(r.reason?.message||r.reason));
   if(missing.length)console.warn(missing.join('；')+'。缺失项保留占位样式，不影响保存。');
   await Promise.allSettled(['sans','serif','number'].filter(key=>data.files.includes(key+'.otf')).map(async key=>{const font=new FontFace('StudentAge '+key,`url("${url(key+'.otf')}")`,{weight:key==='sans'?'500':key==='serif'?'900':'400'});await font.load();document.fonts.add(font);}));settled();
   if(data.files.includes('cursor.png'))hand(url);
   if(missing.length)pending=null;return data;
  })().catch(error=>{pending=null;console.warn(error.message);return null;}).finally(()=>window.STUDIO_CACHE_TASKS?.finish('preview-ui'));return pending;
 }
 /* 播放时用游戏里的手形鼠标，大小跟着画面走 */
 let hands=null;
 async function hand(url){
  hands=await Promise.all([['','cursor.png'],['-pressed','cursor-down.png']].map(([k,name])=>new Promise(r=>{const img=new Image();img.onload=()=>r([k,img]);img.onerror=()=>r(null);img.src=url(name);})));sizeHand();
 }
 function sizeHand(){
  if(!hands)return;const s=Math.max(24,Math.min(96,Math.round(91*Math.min(innerWidth/2560,innerHeight/1440)))),now=s+'@'+devicePixelRatio;if(sizeHand.at===now&&sizeHand.of===hands)return;sizeHand.at=now;sizeHand.of=hands;
  for(const row of hands)if(row){const [k,img]=row,c=document.createElement('canvas'),d=Math.min(2,devicePixelRatio||1);c.width=c.height=s*d;const g=c.getContext('2d');g.imageSmoothingQuality='high';g.drawImage(img,0,0,c.width,c.height);const src=c.toDataURL();document.documentElement.style.setProperty('--game-cursor'+k,d>1?`image-set(url("${src}") ${d}x) 0 0,default`:`url("${src}") 0 0,default`);}
 }
 addEventListener('resize',sizeHand);

 let cgPending=null;
 function loadCG(){if(cgPending)return cgPending;cgPending=(async()=>{
  const url=name=>'/api/cg-ui?resource='+encodeURIComponent(name)+'&token='+encodeURIComponent(window.STUDIO_TOKEN);
  document.documentElement.style.setProperty('--cg-mask',`url("${url('mask.png')}")`);
  await Promise.allSettled(['body','name'].map(async key=>{const font=new FontFace('StudentAge CG '+key,`url("${url(key+'.otf')}")`);await font.load();document.fonts.add(font);}));settled();
 })().catch(error=>{cgPending=null;console.warn(error.message);});return cgPending;}
 const paperImages=new Map();let paperFonts=null;
 const paperUrl=name=>'/api/preview-ui?resource='+encodeURIComponent(name)+'&token='+encodeURIComponent(window.STUDIO_TOKEN);
 function paperImage(name){if(!paperImages.has(name))paperImages.set(name,new Promise((resolve,reject)=>{const i=new Image();i.onload=()=>resolve(i);i.onerror=()=>{paperImages.delete(name);reject(Error('纸条素材读取失败'));};i.src=paperUrl(name);}));return paperImages.get(name);}
 /* 纸条：断行、字号和颜色与正文同一套规则，字形取自游戏的手写字体；贴图里没有的字用正文的黑体 */
 const SPARE="'StudentAge sans','Source Han Sans CN',sans-serif";
 async function drawPaper(canvas,paper){
  const epoch=canvas.paperEpoch=(canvas.paperEpoch||0)+1,T=window.StudentAgePreviewText;
  try{
   if(!await load())return;
   paperFonts||=fetch(paperUrl('paper-fonts.json')).then(r=>{if(!r.ok)throw Error('纸条字体读取失败');return r.json();}).catch(e=>{paperFonts=null;throw e;});
   const fonts=await paperFonts,font=fonts[Number(paper.type)===1?'107':'108']||fonts['108'];
   const [background,...atlases]=await Promise.all([paperImage('paper.png'),...font.atlases.map(paperImage)]);
   if(canvas.paperEpoch!==epoch)return;
   const factor=Math.max(1,Number(paper.scale)||1),w=554*factor,h=558*factor;
   canvas.width=Math.ceil(w*2);canvas.height=Math.ceil(h*2);const ctx=canvas.getContext('2d');ctx.scale(2,2);ctx.drawImage(background,0,0,w,h);
   const f=font.face,point=f.m_PointSize||48,face={up:f.m_AscentLine/point,down:-f.m_DescentLine/point,line:f.m_LineHeight/point},glyph=ch=>font.characters[String(ch.codePointAt(0))];
   const wide=ch=>{const g=glyph(ch);return g?g.m_Metrics.m_HorizontalAdvance/point:T.measure.width(ch,SPARE,500);};
   // 字形贴图只有深浅没有颜色：带颜色的字按颜色各画一层，最后整层染色
   const layers=new Map(),pen=colour=>{if(!colour)return ctx;let g=layers.get(colour);if(!g){const c=document.createElement('canvas');c.width=canvas.width;c.height=canvas.height;layers.set(colour,g=c.getContext('2d'));g.scale(2,2);}return g;};
   function stamp({c,s},x,y){
    const g=glyph(c.ch),k=s/point,{style}=c,to=pen(style.color),wideAs=wide(c.ch)*s;to.save();to.globalAlpha=style.alpha??1;to.fillStyle='#000';
    if(style.u)to.fillRect(x,y-f.m_UnderlineOffset*k,wideAs,f.m_UnderlineThickness*k);if(style.s)to.fillRect(x,y-f.m_StrikethroughOffset*k,wideAs,f.m_StrikethroughThickness*k);
    if(style.i)to.transform(1,0,-.35,1,.35*(y-(g?.m_Metrics.m_Height||0)*k/2),0);
    for(const d of style.b?[-.4,0,.4]:[0])if(!g){to.font=`500 ${s}px ${SPARE}`;to.fillText(c.ch,x+d*k,y);}else{const r=g.m_GlyphRect,m=g.m_Metrics,atlas=atlases[g.m_AtlasIndex||0];if(r.m_Width&&r.m_Height)to.drawImage(atlas,r.m_X,atlas.height-r.m_Y-r.m_Height,r.m_Width,r.m_Height,x+(m.m_HorizontalBearingX+d)*k,y-m.m_HorizontalBearingY*k,m.m_Width*k,m.m_Height*k);}
    to.restore();
   }
   function write(value,x,y,width,height,align){
    const {rows}=T.fit(T.parse(value),{width,wide,face},{height}),top=y+(height-rows.height)/2;
    for(const row of rows){const left=x+(align==='right'?width-row.width:align==='center'?(width-row.width)/2:0);for(const spot of row.spots)if(spot.c.sprite===undefined&&spot.c.ch.trim())stamp(spot,left+spot.x,top+row.base);}
   }
   write(paper.content,50,50,w-100,h-150,Number(paper.alignment)===1?'left':'center');
   write(paper.name,w-100*factor-366.2523,h-30*factor-60,366.2523,60,'right');
   for(const [colour,g]of layers){g.globalCompositeOperation='source-in';g.fillStyle=colour;g.fillRect(0,0,w,h);ctx.drawImage(g.canvas,0,0,w,h);}
   canvas.setAttribute('aria-label',T.plain(paper.content)+' '+T.plain(paper.name));canvas.dataset.paperReady='true';
  }catch(error){canvas.dataset.paperError=window.STUDIO_TELL(error);console.error(error);}
 }
 return {load,loadCG,scale,drawPaper};

})();
