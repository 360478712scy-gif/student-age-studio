/* 分区地图：左侧九个分区、每个分区里的页面、背后的场景（浮城的五处：hall 观测厅、city 雾城、gate 圆门、rain 雨廊、port 空港）。
   归类跟着游戏走：内容在游戏里从哪里触发，就放在哪一页。几张表在游戏里属于同一处时，合成一页的几个页签。
   workshop-features.json 里的旧页面编号都还认得，收藏、历史记录和 AI 工具照旧可用。 */
(() => {
'use strict';
const sections = [
  { id: 'home', label: '总览', icon: 'home', world: 'hall', pages: ['home', 'manifest', 'global-text', 'advanced'] },
  { id: 'story', label: '剧情', icon: 'story', world: 'city', pages: ['story', 'outline', 'external-dialogues', 'goals', 'switches'] },
  { id: 'people', label: '人物', icon: 'people', world: 'gate', pages: ['persons', 'traits', 'states', 'attributes', 'love'] },
  { id: 'phone', label: '手机', icon: 'phone', world: 'city', pages: ['messages', 'space', 'news'] },
  { id: 'things', label: '物品', icon: 'things', world: 'rain', pages: ['items', 'shops', 'crafts'] },
  { id: 'daily', label: '日常', icon: 'daily', world: 'port', pages: ['actions', 'explorations', 'friend-requests', 'television', 'movies', 'anime', 'travel', 'fishing'] },
  { id: 'play', label: '玩法', icon: 'play', world: 'gate', pages: ['minigames', 'plugins', 'negotiation', 'detective-club', 'birthday-party', 'expo'] },
  { id: 'life', label: '人生', icon: 'life', world: 'port', pages: ['endings', 'jobs', 'dating', 'memories'] },
  { id: 'assets', label: '素材', icon: 'assets', world: 'hall', pages: ['images', 'audio', 'videos'] },
];
// label：页签上的短名；words：搜索时也认得的说法
const pages = {
  home: { label: '总览', words: '主页 首页 工坊主页 概况 时间线' }, manifest: { label: '模组信息', words: '标题 介绍 封面 标签 版本' }, 'global-text': { label: '全局文本', words: '界面文字 提示 TextCfg' }, advanced: { label: '全部配置', words: '高级配置 配置表 原始数据 JSON' },
  story: { label: '事件', words: '剧情 对话 分支 选项 台词' }, outline: { label: '大纲', words: '剧情大纲 剧情线 章节 提纲 规划' }, 'external-dialogues': { label: '事件外对话', words: '对话夹' }, goals: { label: '目标', words: '任务 心愿 奖励' }, switches: { label: '条件开关', words: '开关 toggle' },
  persons: { label: '人物', words: '角色 立绘 表情 NPC 成长' }, traits: { label: '特质', words: '人物特质 天赋' }, states: { label: '状态与性格', words: 'buff 性格 效果' }, attributes: { label: '属性', words: '数值 智商 情商 体魄' }, love: { label: '恋爱', words: '约会 恋人 亲密度' },
  messages: { label: '短信', words: '手机 消息 回复' }, space: { label: '企鹅空间', words: 'QQ 空间' }, news: { label: '新闻', words: '报纸 评论 头条' },
  items: { label: '物品与书籍', words: '道具 书 礼物' }, shops: { label: '商店', words: '商品 价格 小卖部 书店 上架' }, crafts: { label: '手工', words: 'DIY 拼装 制作' },
  actions: { label: '行动', words: '地点 按钮 花费' }, explorations: { label: '探索', words: '解锁 发现' }, 'friend-requests': { label: '帮助同学', words: '求助 人缘' }, television: { label: '电视', words: '频道 节目' }, movies: { label: '电影', words: '影院 票价 海报' }, anime: { label: '看番', words: '番剧 漫展 本命' }, travel: { label: '旅游', words: '景点 旅行' }, fishing: { label: '钓鱼', words: '鱼 鱼饵' },
  minigames: { label: '小游戏', words: '关卡 参数 难度' }, plugins: { label: '插件关卡', words: 'UP 校园小游戏 拓展 自建关卡' }, negotiation: { label: '交涉与舌战', words: '辩论 对手 卡牌' }, 'detective-club': { label: '推理社', words: '侦探社 社团 线索 经费' }, 'birthday-party': { label: '生日派对', words: '猜画 连线' }, expo: { label: '世博会', words: '展馆 积分' },
  endings: { label: '结局', words: '结局段落 选项 尾声' }, jobs: { label: '职业', words: '工作 评分 解锁' }, dating: { label: '相亲', words: '对象 门槛' }, memories: { label: '珍贵记忆', words: '人生馆 回忆' },
  images: { label: '图片', words: '背景 CG 立绘 头像 素材库 表情 物品图片 动态配图 地图素材' }, audio: { label: '音乐与音效', words: 'BGM 声音' }, videos: { label: '视频', words: '动画' },
};
/* 并进别的页面的旧编号：[页面, 页签, 名称] */
const alias = {
  'idle-chats': ['external-dialogues', 'chat', '闲聊'], 'gift-events': ['external-dialogues', 'gift', '送礼'], 'flea-market': ['shops', 'flea', '跳蚤市场'], posts: ['space', 'post', '企鹅动态'], comments: ['space', 'post', '评论'], profiles: ['space', 'profile', '个人主页'],
  'love-confession': ['love', 'rate', '表白'], 'love-actions': ['love', 'gate', '约会'], 'love-badminton': ['love', 'badminton', '友谊赛'], 'love-draw': ['love', 'art', '共同绘画'], 'love-wish': ['love', 'tree', '祈福牌'], 'love-lover': ['love', 'lover', '恋人留言'], 'love-breakfast': ['love', 'breakfast', '爱心早餐'],
  'negotiation-decks': ['negotiation', 'rule', '舌战规则'], 'negotiation-topics': ['negotiation', 'topic', '辩题'], 'negotiation-teams': ['negotiation', 'team', '辩论队伍'], 'negotiation-players': ['negotiation', 'player', '舌战对手'],
  'ending-options': ['endings', null, '结局选项'], 'job-unlocks': ['jobs', null, '职业解锁'], events: ['story', null, '事件'],
  backgrounds: ['images', 'bg', '背景'], cgs: ['images', 'cg', 'CG'], portraits: ['images', 'portrait', '立绘'], expressions: ['images', 'portrait', '表情'], avatars: ['images', 'avatar', '头像'], pictures: ['images', 'item', '其他图片'], resources: ['images', 'native', '原版素材'],
};
const resolve = id => alias[id]?.[0] || id, tabOf = id => alias[id]?.[1] || null;
const membersOf = id => [id, ...Object.keys(alias).filter(k => alias[k][0] === id)];
const sectionOf = id => sections.find(s => s.pages.includes(resolve(id)));
// 哪一页的代码在哪个包里；没列的随外壳一起加载
const packs = { outline: ['outline'], media: ['television', 'movies', 'news', 'anime'], daily: ['actions', 'explorations', 'friend-requests'], outdoor: ['travel', 'fishing', 'expo'], things: ['items', 'shops', 'crafts'], love: ['love'], play: ['minigames', 'detective-club', 'birthday-party'], duel: ['negotiation'], life: ['endings', 'jobs', 'dating', 'memories'], people: ['persons', 'traits', 'states', 'attributes'], text: ['switches', 'global-text', 'advanced'], assets: ['images', 'audio', 'videos', 'plugins'], talks: ['external-dialogues'], phone: ['messages', 'space'], goals: ['goals'] };
const packOf = id => Object.keys(packs).find(k => packs[k].includes(id)) || null;
window.DeskMap = { sections, pages, alias, packOf, resolve, tabOf, membersOf, sectionOf, label: id => pages[id]?.label || alias[id]?.[2] || pages[resolve(id)]?.label || id };
})();
