// 预览里条件和效果的提示：措辞、判断和换算与原版一致
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c]);
const conditions=JSON.parse(fs.readFileSync('standalone/condition-templates.json','utf8'));
const find=(kind,row)=>conditions.filter(t=>Object.entries(t.match||{}).every(([i,v])=>Number(row[i])===Number(v))).sort((a,b)=>Object.keys(b.match||{}).length-Object.keys(a.match||{}).length)[0]||null;
const window={Desk:{esc,logic:{find,param:(t,i)=>(t.parameters||[]).find(p=>p.index===i)}},StudentAgePreviewText:{fill:text=>text.replace('{521}','你的恋人')}};
vm.runInNewContext(fs.readFileSync('standalone/play-notes.js','utf8'),{window,document:{},console});
const {say,tip,checks,judge,effects,TABLES}=window.StudentAgeNotes,same=(a,b,note)=>assert.equal(JSON.stringify(a),JSON.stringify(b),note);
const named=o=>Object.fromEntries(Object.entries(o).map(([k,v])=>[k,{name:v}]));
const tables={
 TextCfg:named({139:'{0}是{1}',187:'敬请期待',2002:'{0}的好感≥{1}',2003:'{0}的好感<{1}',2009:'有认识的人',2011:'已获得{0}',2018:'成绩是前{0}名',2023:'已掌握“{0}”知识',2025:'掌握“{0}”学习方法',2028:'{0}已行动{1}次',2036:'{0}或以上',2038:'{0}至{1}之间',2039:'{0}≥{1}',2040:'{0}＜{1}',2041:'{0}≤{1}＜{2}',2042:'任一人格≥{0}',2043:'{0}+{1}≥{2}',2046:'{0}-{1}≥{2}',2049:'{0}与{1}是主人格',2050:'{0}是可用人格',2063:'当前是{0}季',2070:'价值观{0}已激活',2071:'价值观{0}未激活',2076:'辩论{0}次',2077:'{0}成功',2085:'具有状态{0}',2102:'已掌握“{0}”专长',2109:'学习段位达到{0}',2111:'你是单身',2112:'你已经脱单',2114:'{0}不是你的恋人',2122:'已开启{0}人生观',2127:'你的{0}不低于{1}',5001:'有人记住了你的选择'}),
 PersonAttrCfg:{1:{name:['智力'],sprite:[1]},2:{name:['情商'],sprite:[2]},4:{name:['体魄']},8:{name:['精力恢复'],sprite:[0]},103:{name:['开放']},106:{name:['理性']},501:{name:['正直']}},
 PersonCfg:named({101:'罗晓纯',102:'薛诗蕾'}),OtherRelationCfg:named({2:'朋友'}),PersonStateCfg:named({31:'生病'}),ItemCfg:named({1001:'存钱罐'}),RenshengguanTypeCfg:named({1:'进步'}),IntentCfg:named({10120:'给可乐喂食'}),ActionCfg:named({7:'买菜',8:'织毛衣'})
};
const store=(more={},all=tables)=>({ref:(t,id)=>all[t]?.[id],S:{grade:1},doc:{},...more}),mine=store();

// 措辞：编号、次序和取整照原版的判定代码
for(const [row,want]of [
 [[4,1,1,50],'智力≥50'],[[4,2,1,50],'智力＜50'],[[4,3,1,10,50],'10≤智力＜50'],[[4,4,5],'任一人格≥5'],[[4,11,1,2,5.9],'智力+情商≥5'],[[4,22,1,2,5],'智力-情商≥5'],
 [[4,101,1,103,106],'开放与理性是主人格'],[[4,101,2,103],'开放是可用人格'],[[4,101,0,103],''],[[4,40,1,1,102],'你的智力不低于薛诗蕾'],[[4,-44,1,2],''],[[4,33,1,.9],''],
 [[7,1,101,5],'罗晓纯的好感≥5'],[[7,-1,101,5],'罗晓纯的好感<5'],[[7,0,101,2],'罗晓纯是朋友'],[[7,9],'有认识的人'],[[7,1,999,5],''],[[52,1,-1],'你是单身'],[[52,1,1],'你已经脱单'],[[52,2,-1,102],'薛诗蕾不是你的恋人'],
 [[3,1,350504],''],[[3,2,9101],''],[[3,-3,1],''],[[3,30,1],''],[[3,4,10101],'价值观心浮气躁已激活'],[[3,-4,10101],'价值观心浮气躁未激活'],
 [[1,12,1,7],'初一或以上'],[[1,12,101,1,6],'一年级至六年级之间'],[[1,99,1],''],[[1,20,2],''],[[2,4,3],'当前是秋季'],[[2,4,5],''],[[6,21,1],'已开启进步人生观'],[[6,21,-1],'已开启人生观'],
 [[8,1,31],'具有状态生病'],[[10,50,10],'成绩是前10名'],[[10,6,1103],'已掌握“成语”知识'],[[10,8,101],'掌握“学习小组”学习方法'],[[10,100,8],'学习段位达到学霸'],[[10,100,9],''],[[5,8,1,211],'已掌握“篮球新手”专长'],
 [[60,1,1001],'已获得存钱罐'],[[60,-1,1001],'已获得存钱罐'],[[60,2,1],''],[[0,1,.125],'12.5%成功'],[[31,1,2,3],'辩论{0}次'],[[999,999],'敬请期待'],[[999,1000],''],[[100,10,21],''],[[4,1,1],''],[[77,1],''],['x','']
])assert.equal(say(row,mine),want,JSON.stringify(row));
assert.equal(say([12,1,7,2,8],mine),'买菜已行动2次');assert.equal(say([12,1,7,2,8],store({doc:{protagonistGender:2}})),'织毛衣已行动2次');
// 推荐值：年级以事件前提为准，没有写就按学段
assert.equal(say([4,44,1,1.5],mine),'智力≥240');assert.equal(say([4,44,1,1.5],store({S:{grade:0}})),'智力≥15');assert.equal(say([4,44,2,1],store({S:{grade:1,event:5},doc:{events:{5:{condition:[[3,1,2],[1,12,101,11,12]]}}}})),'情商≥800');
// 选单里列出的每一种条件都不会露出指令原文或空缺的参数
const anything={ref:t=>t==='TextCfg'?{name:'甲{0}乙{1}丙{2}'}:{name:'名'},S:{grade:1},doc:{}};for(const t of conditions)for(const text of [say(t.template,anything),tip(t.template,true,anything)?.html||''])assert(!/自定义|undefined|NaN|null|\[/.test(text),t.label+' → '+text);
same(tip([8,1,31],false,mine),{html:'<span style="color:#ff0000">×具有状态<span style="color:#0070ff">生病</span></span>'});same(tip([1,12,1,7],false,mine),{html:'初一或以上'});assert.equal(tip([3,2,1],true,mine),null);

// 获得的是物品还是书籍看编号；技能经验和派对气氛也有提示
{const shop={...tables,ItemCfg:named({1001:'存钱罐'}),BookCfg:named({3001:'《围城》'}),SkillCfg:named({2:'篮球'})},said=rows=>effects(rows,{store:store({},shop),persons:{},grade:1,asset:x=>x}).map(n=>n.html.replace(/<[^>]*>/g,''));
 same(said([[60,1,3001,1]]),['获得书籍《围城》']);same(said([[60,2,1001,1]]),['获得物品存钱罐']);same(said([[60,2,3001,1],[60,1,1001,1]]),['获得书籍《围城》','获得物品存钱罐']);same(said([[6,1,2,10],[90,3,2,-5]]),['篮球经验+10','气氛-5']);}

// 判定：经过的算发生过，摆出来却没有选的选项算没选过，看不出来的由菜单决定
const seen={events:new Set([5]),options:new Set([1]),offered:new Set([1,2]),talks:new Set([9])},sure=(row,mode='yes')=>{const v=judge([row],{seen,mode});return [v.ok,v.sure];};
same(sure([3,2,1]),[true,true]);same(sure([3,2,2]),[false,true]);same(sure([3,-2,2],'no'),[true,true]);same(sure([3,-2,1]),[false,true]);same(sure([3,2,3]),[true,false]);same(sure([3,2,3],'no'),[false,false]);same(sure([3,2,3],'ask'),[null,false]);
same(sure([3,2,2,1]),[true,true]);same(sure([3,2,2,3],'no'),[false,false]);same(sure([3,-2,1,2],'no'),[true,true]);same(sure([3,3,9],'no'),[true,true]);same(sure([3,-3,8],'no'),[false,false]);same(sure([3,1,5],'no'),[true,true]);same(sure([3,1,5,0,2]),[true,false]);same(sure([999,999]),[false,true]);
// 逐次选择时：选了“未满足”，看不出来的条件显示为没满足，已经确定的不变
{const {settle}=window.StudentAgeNotes,v=judge([[3,2,1],[4,1,1,5]],{seen,mode:'ask'});assert.equal(v.ok,null);same(settle(v,false).each,[true,false]);same(settle(v,true).each,[true,true]);}
assert.equal(judge([[3,2,2],[4,1,1,5]],{seen,mode:'yes'}).ok,false);assert.equal(judge([],{seen,mode:'no'}).ok,true);

// 弹出的提示
const shown=(rows,text,ok=true)=>checks(rows,text,{ok,each:rows.map(()=>ok)},{store:mine}).map(n=>n.html.replace(/<[^>]*>/g,''));
same(shown([[4,1,1,50]],null),['√ 智力≥50']);same(shown([[4,1,1,50]],null,false),['× 智力≥50']);same(shown([[7,1,101,5]],null),[]);same(shown([[3,2,5],[7,1,101,5]],'1'),['√ 罗晓纯的好感≥5']);same(shown([[4,1,1,50]],'x不提示'),[]);same(shown([[4,1,1,50]],'勇气',false),['× 勇气']);same(shown([],'直接弹出'),['直接弹出']);same(shown([],'x'),[]);same(shown([],''),[]);
assert.equal(checks([[1,12,1,7]],'1',{ok:false,each:[false]},{store:mine})[0].html,'<span class="down">× </span>初一或以上');

// 效果：倍数按学段换算，以资料库里的单位为准
const context=(grade,all=tables)=>({store:store({},all),persons:{101:{name:'罗晓纯'}},grade,asset:path=>path}),said=(rows,ctx=context(1))=>effects(rows,ctx).map(n=>n.html.replace(/<[^>]*>/g,''));
same(said([[1,22,501,1]],context(0)),['正直+4']);same(said([[1,22,1,2]]),['智力+4']);same(said([[1,22,1,2]],context(1,{...tables,AttrUnitCfg:{1:{values:[1,7,9]}}})),['智力+14']);same(said([[20,22,101,1]],context(2)),['罗晓纯的好感+6']);same(said([[1,1,1,-2.55]]),['智力-2.6']);
same(said([[2,998,109,1,1],[52,6],[70,1,10120],[999,10,5001]]),['心态转变为高兴','你和你的恋人分手了','新的目标：给可乐喂食','有人记住了你的选择']);same(said([[2,998,109,2],[60,-1,1001,1],[1,2,1,50],[1,1,321,5],[70,-1,10120]]),[]);
assert(TABLES.includes('TextCfg')&&TABLES.includes('IntentCfg')&&new Set(TABLES).size===TABLES.length);
console.log('play-notes: native wording, offered-but-unpicked options and stage units passed');
