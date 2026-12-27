<!-- 关于：剧情 CG、结局 CG 与 Q 版 CG -->
<!-- 关键词：CG 插画 结局 Q版 回忆 人物设定图 参考图 -->

### 制作步骤

插画与立绘必须认得出是同一个人物，因此先取人物设定图，再生成画面。

1. **取设定图**：`prepare_portrait(kind="cg", people=[…], look="…")`。工具取每位人物在游戏中的正面立绘（原版人物由动态立绘绘出，模组人物取已导入的立绘），连同两张其他表情的脸与全身，排成每人一张的设定图；再从立绘上量出发色、瞳色、肤色、发长、饰物的左右位置、服装颜色与身高差，一并写进提示词；量不准的项目不写，以设定图为准。
   - `people` 把主要人物写在最前，最多四位。每位可写 `outfit`（服装）、`expression`（表情）、`doing`（英文，正在做的动作）、`marks`（英文，立绘上不明显的标志，例如 `a small mole under the left eye`）。原版人物另有静态版本时，写名称取静态版本的服装，写编号取原版服装。
   - `look` 用英文写画面：一句话说明人物在何处做何事；地点与看得见的物件；时间、光的方向与颜色；镜头远近与角度；气氛与主色。不写人物长相，写了会与设定图冲突。
   - `place` 写背景的编号、名称或本机图片。画面须与剧情中的背景一致时使用。
2. **生成**：把返回的 `references` 按顺序全部附上，`prompt` 原样使用，每次生成一张 16:9 横图。不另附其他立绘、截图或网上的图片。
3. **核对并导入**：`finish_portrait(job, results)` 找出每张脸与立绘并排，检查发色与瞳色，通过后导入为 CG。逐项对照脸型、眼睛、眉毛、刘海与分缝、发长、饰物的左右位置、痣与眼镜、服装，再看手指、人数与文字。
4. **重画**：有不一致时，把差异写成一句英文加在 `prompt` 末尾，例如 `Person A's hair is dark brown, not black; the hair clip is on the left side of the picture.`，仍附原来的 `references` 重新生成，再次调用 `finish_portrait`，会替换同一张 CG。不在旧图上反复改图，画质会逐次下降。

- 同一段剧情有几张 CG 时，每张都从第 1 步取设定图。不用上一张 CG 作人物参考，差异会逐张累积。
- 人物没有立绘时，先用 `kind="portrait"` 定稿立绘。
- 没有人物的画面按下面的提示词直接生成，用 `import_assets` 导入。没有 `prepare_portrait` 工具时也按下面的提示词生成，每位人物附一张定稿立绘。

### 剧情 CG 和结局 CG

**规格**

- 2560×1440，不透明。结局里出现主角的图多数有男、女两版：同一构图同一背景，只换主角，后缀 `_1` 男、`_2` 女。
- 主角脸中心在宽度 38–62%、高度 22–35%（从上往下）。头高占画面：近景 35–45%，中景 25–33%，远景 12–20%。脚一般不入画〔目测 18 张〕。
- 最下面 25% 只放衣服、手、前景：字幕在从下往上 7–25% 处，整块 0–42% 还会压一层黑色渐变。
- 比立绘丰富：平涂上叠柔和渐变，暗部有暖反光，发丝有光泽，头发和肩膀有明亮轮廓光，背景虚化，飘花瓣、叶子、灰尘、光斑。
- 常见手法〔目测〕：玩家第一人称的手从右下伸入；画面倾斜 5–15°；树影光斑落在脸上；背景路人背对或没有五官。
- 影调（10%–90%）：最暗 6–58，中间 56–186，最亮 188–255，饱和度中位 14–56%。

**提示词（英文）**

```
Event illustration for a 2D school-life visual novel, 16:9, 2560 x 1440. Moment: {ONE SENTENCE: WHO DOES WHAT, WHERE}.
Characters: {NAME A: hair, eyes, clothes, mark}{; NAME B: ...}. Take face, hair, eyes and clothes from the attached portraits and do not redesign them.
Place: {PLACE}, southern Chinese city, {YEAR}. Light: {TIME, DIRECTION, COLOUR}.
Shot: {close-up | medium | wide}, camera {level | slightly tilted | looking down | looking up}{, first-person view: the player's own {bare | school-jacket} arm enters from the lower right}. Main face centred at {38-62} % of the width and {22-35} % from the top; head height {35-45 | 25-33 | 12-20} % of the picture. The lowest quarter holds only clothes, hands or blurred foreground.
Rendering: same clean anime design and thin warm-brown lines as the portraits, but richer: cel shading softened with gradients, warm reflected light in the shadows, glossy hair strands, strong key light with gentle bloom, bright rim light on hair and shoulders, softly blurred background, a few floating {petals | leaves | dust motes | sparks | light circles}.
People in the background are turned away or have blank faces and are out of focus.
Mood: {MOOD}. Main colours: {COLOURS}. Wholesome and age-appropriate.
```

**提示词（中文）**

```
2D 校园视觉小说的事件插图，16:9，2560×1440。瞬间：{一句话：谁在哪里做什么}。
人物：{甲：发型、眼睛、服装、标志物}{；乙：……}。脸、头发、眼睛和衣服以附上的立绘为准，不要重新设计。
地点：中国南方城市的 {地点}，{年份} 年。光：{时间、方向、颜色}。
镜头：{近景 | 中景 | 远景}，{平视 | 略微倾斜 | 俯视 | 仰视}{，第一人称：玩家自己的手（{光着 | 穿校服外套}）从右下伸入}。主角的脸中心在宽度 {38–62}%、从上往下 {22–35}% 处，头高占画面 {35–45 | 25–33 | 12–20}%。最下面四分之一只有衣服、手或虚化的前景。
画法：和立绘一样干净的动漫造型、细的暖褐线条，但更丰富：平涂上叠柔和渐变，暗部有暖色反光，发丝有光泽，主光明亮并轻微泛光，头发和肩膀有轮廓光，背景虚化，空中有少量 {花瓣 | 叶子 | 灰尘 | 火星 | 光斑}。
背景里的人背对镜头或没有五官，并且虚化。
气氛：{气氛}。主色：{颜色}。内容健康，符合人物年龄。
```

**负面清单**

```
redesigned face, different hair colour, extra fingers, fused hands, face in the lowest quarter, head cropped at the top, text, subtitles, speech bubble, watermark, frame, photo, 3D render, sexualised pose, revealing clothes, wet clothes, smartphone (scenes before 2013), detailed faces in the crowd
改脸、改发色、多余手指、粘连的手、脸在最下面四分之一、头顶被裁、文字、字幕、气泡、水印、边框、照片、3D、性化姿势、暴露或湿身、智能手机（2013 年以前）、路人五官清晰
```

**参考图**：`prepare_portrait` 返回的 `references`，每位人物一张设定图，写了 `place` 时最后一张是地点。没有该工具时，每位人物附定稿立绘 1 张、地点 1 张，并写清用途：“图 1 是甲，图 2 是乙，图 3 是地点”。

### Q 版 CG

人物设定图同样由 `prepare_portrait(kind="cg")` 取得：附上返回的 `references`，提示词改用本节的模板，不使用返回的 `prompt`，也不调用 `finish_portrait`。

**规格**：1920×1080。中间一块画框，横向 355–1561、纵向 61–1034（从上往下，1207×974），画框外透明。头发、手、道具、感叹号可以冲出画框，范围不超过横向 129–1753、纵向 4–1078。画框和冲出部分外面围一圈 9–13 像素的主题色线，一张图一种颜色：橙 `#fe9606`、粉 `#fe91ba`、天蓝 `#76cbfb`、草绿 `#93b942`、薄荷 `#57dbac`、红 `#a80301`、棕 `#7c3302`。人物 2–2.5 头身〔目测〕，头大手小，表情夸张；背景简化，角上有网点；漫画符号是奶黄色配橙边。

```
Chibi gag illustration, 16:9, 1920 x 1088. The attached sheets show who is in it, for identity only. One landscape picture panel fills x 355-1562, y 61-1035; everything outside the panel is flat pure green #00B140. In the panel: {CHARACTERS} as 2 to 2.5 heads tall chibis with big round heads, small bodies and small hands, same parting, fringe, hair length and colour, eye colour, ornaments and clothes as on the sheets, {ACTION}, exaggerated {EMOTION}. Let {hair tips | an arm | a prop | exclamation marks} break out over the green area.
Thin dark lines, soft cel shading, shiny hair, pink cheeks. Background inside the panel simplified from {PLACE}, slightly darker than the figures, halftone dots fading in from one corner. Comic marks are cream with an orange edge.
No panel border and no outline around the figures (added later), no text{ except the sound word "{1-2 CHARACTERS}"}.
```

```
Q 版搞笑插图，16:9，1920×1088。附上的设定图只用来认人。一块横向画框占横向 355–1562、纵向 61–1035，画框外全部是纯绿 #00B140。画框里：{人物} 画成 2–2.5 头身的 Q 版，头大而圆，身体和手很小，分缝、刘海、发长、发色、瞳色、饰物与衣服同设定图，正在{动作}，表情夸张地{情绪}。让{发梢 | 手臂 | 道具 | 感叹号}冲出到绿色区域。
细深色线，柔和的赛璐璐明暗，头发有光泽，脸颊粉红。画框内的背景由{地点}简化而来，比人物略暗，一角有渐隐的网点。漫画符号用奶黄色配橙边。
不要画框边线，不要给人物加描边（后面统一加），没有文字{，只有拟声字“{1–2 个字}”}。
```

负面清单：`realistic proportions, panel border, white outline, long text, green objects inside the panel`（写实比例、画框边线、白描边、长文字、画框内出现同样的绿色）
后期：用 `cut_out` 去绿底（`trim` 写 false，保留画布），再用 `import_assets` 导入为 CG。画幅不是 16:9 时左右会被裁去，冲出画框的部分应离边缘 3% 以上。编辑器没有加整圈描边的工具，需要描边时请告知作者在绘图软件中添加。原版样例：`cg2/cg_jun_guangbo`、`cg2/cg_dashu`、`cg2/cg_luo_shejiao`。
