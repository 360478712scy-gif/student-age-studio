'use strict';
// Display labels only. Python reads the same marked JSON; neither helper edits configuration rows.
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.StudentAgeAssetNames=api;})(typeof window==='object'?window:globalThis,()=>{
const LABELS = /* ASSET_LABELS_START */ {
  "background": {
    "img_ktv":"卡拉OK包厢", "img_woshi":"卧室", "img_future":"未来场景", "img_memory":"回忆场景",
    "img_chengxuyuan":"程序员工作场景", "img_gongdi":"建筑工地", "img_hospital":"医院", "img_room":"房间",
    "img_waimai":"外卖工作场景", "img_lab":"实验室", "img_futureclass":"未来教室", "img_controlroom":"控制室",
    "img_spaceship":"飞船内部", "img_dnd_town":"冒险小镇", "img_jiuguan":"酒馆", "img_huiketing":"会客厅",
    "img_map_2":"地图（二）", "img_bowuguan":"博物馆", "img_quanjiafu2":"全家福（二）", "img_shuju":"数据画面",
    "img_xxzoulang":"小学教学楼走廊", "img_xxjiaoshi":"小学教室", "img_jiaoshi":"教室", "classroom":"教室", "corridor":"走廊", "bedroom":"卧室", "hospital":"医院"
  },
  "cg": {
    "shudianqingshu":"书店情书", "kaixuechuyu":"开学初遇", "fengkuangdexiangji":"疯狂的相机", "quanjiafu":"全家福",
    "youxikaichang":"游戏开场", "youxikaichang_b":"游戏开场（二）", "toukanlimuqing":"偷看场景", "zhuangjianqinglvqinwen":"撞见情侣亲吻",
    "jiawawa":"夹娃娃", "weimao":"喂猫", "xinyuanhe2":"心愿盒（二）", "xueshileishuaidao":"薛诗蕾摔倒",
    "chengliangdajia":"程良打架", "linjiayupaobu":"林嘉宇跑步", "chengliangwucan":"程良的午餐", "guigushi":"鬼故事",
    "xiaojunbl":"谭梓君插画", "xiaoshengchu":"小升初", "xueshileipaidui":"薛诗蕾排队", "jiegexiaohuangshu":"梁超杰看书",
    "chengliangxihuan":"程良的心意", "xiaoqingyamao":"肖清雅与猫", "linjiayuduguo":"林嘉宇插画（990026）", "linjiayuheshui":"林嘉宇喝水",
    "chenglianghejiu":"程良喝酒", "honggehui":"红歌会", "mengshipin":"孟怀安插画（990030）", "chunshafa":"罗晓纯坐沙发",
    "chunzhaili":"罗晓纯插画（990032）", "chunweikele":"罗晓纯喂可乐", "jiegesongli":"梁超杰送礼", "mengtiaowu":"孟怀安跳舞",
    "linbinggan":"林嘉宇与饼干", "junhuamao":"谭梓君与猫", "xiejiaolian":"谢辰晖与教练", "xiezhuazaolian":"谢辰晖插画（999002）",
    "chenchifan":"陈心慈吃饭", "chenbaba":"陈心慈与爸爸"
  },
  "avatar": {
    "img_dog":"小狗", "img_xiyi":"蜥蜴", "img_chuangmao":"窗边的猫", "img_bird":"小鸟", "img_yun":"云", "img_gufang":"雾中房屋",
    "img_hua":"花朵图案", "img_ziran":"自然", "img_lin":"树林", "img_shu":"树", "img_xi":"溪流", "img_shan":"山",
    "img_ri":"太阳", "img_starsky":"星空", "img_galaxy":"星球", "img_pumpkin":"南瓜", "img_jiazhuang":"家装", "img_bird2":"小鸟（二）",
    "img_chouxiang":"抽象", "img_congzhongren":"丛中人", "img_sunrise":"日出", "img_xiaohua":"小花", "img_galaxy2":"星球（二）", "img_xuanzhuankazhi":"旋转卡纸",
    "img_coffee":"咖啡", "img_dongjing":"冬景", "img_dongwuaiqing":"动物爱情", "img_galaxy3":"星球（三）", "img_girl":"女孩", "img_huanxiong":"浣熊",
    "img_lvgezi":"绿格子", "img_shari":"沙漠落日", "img_shukafei":"书与咖啡", "img_shumao":"书与猫", "img_tuwen":"图纹", "img_zaocan":"早餐",
    "img_zixingche":"自行车", "img_fengjing":"风景", "img_fengjing2":"风景（二）", "img_fengjing3":"风景（三）", "img_fengjing4":"风景（四）", "img_youleyuan":"游乐园",
    "img_star":"星星", "img_dreamstar":"梦中的星星", "img_aixinmao":"爱心猫", "img_qiutian":"秋天", "img_fenhua":"粉花", "img_beiying":"背影",
    "img_xueshan":"雪山", "img_chonglang":"冲浪", "img_lanxingkong":"蓝色星空", "img_jita":"吉他", "img_miao":"小猫", "img_jianbixin":"简笔爱心",
    "img_nvshengbaoxiong":"抱抱熊", "img_erjimao":"耳机猫", "img_guduhezi":"孤独盒子", "img_heinv":"黑发女孩", "img_hongfa":"红发", "img_laoshu":"老鼠",
    "img_maoqiu":"毛球", "img_ningmeng":"柠檬", "img_qie":"企鹅", "img_shuiyu":"睡鱼", "img_robot":"机器人", "img_yunv":"雨中女孩",
    "img_juzi":"橘子", "img_renhegou":"人和狗", "img_suixing":"碎星", "img_tianshi":"天使", "img_tomato":"番茄", "img_wuya":"乌鸦",
    "img_yipenhua":"盆花", "img_zonggou":"棕狗", "img_baichuju":"白雏菊", "img_beikehaixing":"贝壳与海星", "img_chaiquan":"柴犬", "img_fentaohua":"粉桃花",
    "img_haian_fenglang":"海岸风浪", "img_haioujiaoshi":"海鸥与礁石", "img_hupan_riluo_feiniao":"湖畔日落", "img_konglong":"恐龙", "img_luobotuzi":"萝卜兔子", "img_maomikafeibei":"猫咪咖啡杯",
    "img_maoxianmao":"毛线猫", "img_maque":"麻雀", "img_niaoju":"鸟居", "img_qingwa":"青蛙", "img_qingxinningmeng":"清新柠檬", "img_senlinhuli":"森林狐狸",
    "img_shouhuihuli":"手绘狐狸", "img_shouhuilu":"手绘小鹿", "img_shouhuitaiyang":"手绘太阳", "img_shouhuixiaoxiong":"手绘小熊", "img_siyecaotuzi":"四叶草兔子", "img_sumiao_mao":"素描猫",
    "img_xiaofanchuan":"小帆船", "img_xueshanrenjia":"雪山人家", "img_youhuaban":"油画板", "img_food_sandwich":"三明治", "img_food_burger":"汉堡", "img_anim_dog":"卡通狗",
    "img_anim_cat":"卡通猫", "img_ghost":"幽灵", "img_ghost2":"幽灵（二）", "img_huihua":"绘画", "img_huazhongzhuiluo":"画中坠落", "img_gou":"长毛狗",
    "img_gou2":"黑狗", "img_heimao":"黑猫", "img_heimao2":"黑猫（二）", "img_yunduoguai":"云朵怪", "img_yusan":"雨伞", "img_zhentougou":"枕头狗",
    "img_zisehua":"紫色花", "img_zongsemao":"棕色猫", "img_baihuaping":"白花瓶", "img_fengyeshu":"枫叶与书", "img_ningmengshui":"柠檬水"
  },
  "audio": {
    "door/open":"开门声", "door_open":"开门声", "open_door":"开门声", "opendoor":"开门声",
    "door/close":"关门声", "door_close":"关门声", "close_door":"关门声", "closedoor":"关门声",
    "door/knock":"敲门声", "door_knock":"敲门声", "knock_door":"敲门声", "knockdoor":"敲门声",
    "footsteps":"脚步声", "footstep":"脚步声", "rain":"雨声", "thunder":"雷声", "wind":"风声",
    "bell":"铃声", "click":"点击声", "typing":"打字声", "telephone_ring":"电话铃声"
  },
  "speakers": {"jiege":"梁超杰", "chun":"罗晓纯", "xue":"薛诗蕾", "chen":"陈心慈", "jun":"谭梓君", "qingya":"肖清雅", "meng":"孟怀安", "lin":"林嘉宇", "chengliang":"程良", "xie":"谢辰晖"},
  "voiceActions": {"greeting":"问候", "talk":"对话语音", "bye":"告别"}
} /* ASSET_LABELS_END */;
const text=value=>typeof value==='string'?value.trim():'';
const han=value=>/[\u3400-\u9fff]/.test(value);
function normalize(value){return text(value).replace(/\\/g,'/').replace(/[?#].*$/,'').replace(/^\.?\//,'').replace(/^assets\/(?:resources\/)?/i,'').replace(/\.(?:png|jpe?g|webp|gif|bmp|wav|ogg|mp3|flac|aac|prefab)$/i,'').toLowerCase();}
function paths(row){const out=[];for(const field of ['url','urls','assetPath','icon','icon_xx','url2']){const value=row?.[field];for(const item of Array.isArray(value)?value:[value]){const path=normalize(item);if(path&&!out.includes(path))out.push(path);}}return out;}
function explicit(row){const name=text(row?.name)||text(row?.title);if(!name)return '';const normalized=normalize(name),resources=paths(row);if(/[\\/]/.test(name)&&resources.includes(normalized))return '';if(resources.some(path=>path.startsWith('mods/')))return name;return resources.some(path=>normalized===path||normalized===path.split('/').pop())&&!han(name)?'':name;}
// Whoever lists a whole table looks its authored names up once: Map of path to [place in the table, name].
function index(records){const out=new Map();Object.values(records||{}).forEach((row,at)=>{const label=explicit(row);if(han(label))for(const path of paths(row))if(!out.has(path))out.set(path,[at,label]);});return out;}
function name(row,kind,records){
  row=row&&typeof row==='object'?row:{};const given=explicit(row);if(given)return given;
  const resources=paths(row),known=records instanceof Map,values=known?[]:Array.isArray(records)?records:Object.values(records||{});
  if(known){const first=resources.map(path=>records.get(path)).filter(Boolean).sort((a,b)=>a[0]-b[0])[0];if(first)return first[1];}
  // Reuse actual game names before translating technical filenames. This also
  // resolves older low-ID background rows through their named high-ID peers.
  for(const other of values){const label=explicit(other);if(han(label)&&paths(other).some(path=>resources.includes(path)))return label;}
  const labels=LABELS[kind]||{};
  for(const resource of resources){const stem=resource.split('/').pop();if(labels[resource]||labels[stem])return labels[resource]||labels[stem];
    if(kind==='audio'){
      const voice=resource.match(/(?:^|\/)npc\/(xx_)?([a-z]+)_(greeting|talk|bye)(?:_(\d+))?$/);
      if(voice&&LABELS.speakers[voice[2]])return (voice[1]?'小学 · ':'')+LABELS.speakers[voice[2]]+' · '+LABELS.voiceActions[voice[3]]+(voice[4]?' '+Number(voice[4]):'');
      const numbered=stem.match(/^(.*?)[_-]?(\d+)$/);if(numbered&&labels[numbered[1]])return labels[numbered[1]]+' '+Number(numbered[2]);
    }
    if(han(stem))return stem;
  }
  const type=kind==='audio'?({1:'背景音乐',3:'环境音'}[row.type]||'音效'):({background:'场景',cg:'插画',portrait:'人物立绘',avatar:'头像',item:'物品'}[kind]||'素材');
  return type+(row.id!==undefined&&row.id!==null&&String(row.id)!==''?' '+String(row.id):'（未命名）');
}
return {name,index};
});
