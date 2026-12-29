# AI 工具：编辑器内的助手、MCP 与命令行

三种用法共用同一套工具（`standalone/studio_mcp.py` 声明，`studio_agent.py`、`studio_author.py`、`studio_records.py`（配置表）、`studio_people.py`（人物、短信、动态）、`studio_outside.py`（事件外对话）、`studio_outline.py`、`studio_craft.py`（按原版习惯编排演出与核对，规则在 `craft.py`）、`studio_finish.py`（写入后的编排、配乐与试播）、`stage_picture.py` 与 `assistant_eyes.py`（分镜与导演指令）、`studio_chapter.py`（一章所需的材料、篇幅、可补写之处与文字习惯）、`studio_batch.py`（整条线换曲、调整数值）、`studio_switch.py`（去掉开关）、`scoring.py` 实现），全部经过编辑器自身的保存流程：

- 读到的内容与编辑器一致，包括尚未保存的修改。
- 写入前核对版本。同一模组被编辑器、游戏或其他窗口改动时自动合并，不会覆盖他人的修改。
- 返回的 `problems` 是内容上的问题，不影响保存，应当接着改好。
- `create_events` 与 `add_lines` 写入后由 `studio_finish.py` 接着处理：编排站位、表情、动作与开场背景，修好只涉及画面的问题，按剧本中的【气氛】配乐（仅限新事件），再试播到每个选项至少选中一次（最多 12 种走法），结果写在 `staged`。编辑器外的程序一次写入多个事件时，全部演出一次保存。不足 8 句、状态为“草稿”或写了 `staging: "manual"` 的事件保持原样，已有的演出不改动。写入成功后，编排出错不会使写入失败。
- 需要由编写者处理的内容列入 `unfinished`（篇幅、触发设置、没有情绪的剧本、旁白的写法、只用台词转述的短信与动态等），按先后排列，每项附可直接使用的调用，其中的“……”须先填写，原样提交时退回一次（`studio_script.filled`）；`next` 为接下来要做的一项（`studio_craft.unfinished`）；编辑器外的程序按大纲写作时，`next` 末尾附取得下一章资料的 `get_outline` 调用，直到各章写完。状态为“草稿”的事件不列。
- 重复提交同一内容时返回 `code: exists` 与已有的编号，不写第二份：事件（标题、开头台词与选项相同，且不在另一条剧情线）、事件外对话、短信、动态、大纲（同名）与内容相同的记录。确实需要第二份事件时写 `copy_of`。
- `update_event` 的修改会使原本能触发的事件不再触发（互相等待、时间已过、所等的事件已停用等）时，先退回一次并逐个说明原因，原样再次提交即写入（`studio_agent._stranded`，依据 `mod_check.never`）。主动停用的事件本身不在此列。
- 较长的调用（`studio_mcp.LONG`）被退回时，内容保留在本次会话中。再次调用同一工具只写 `retry: {"原文片段": "改为"}`，其余沿用上次提交的内容，另写的参数替换原来的；成功写入后不再保留。
- 一次写入多句时，人物没有的表情按原版改用最接近的画面，并在 `notes` 中写明；`edit_line` 改单句时直接拒绝并列出可用的表情。
- `suggest_staging` 的 `event` 可为数组，一次编排多个事件，`feelings` 的键为完整的句编号。`offStage` 为旁白写到却不在台上的人，`parted` 为有人离开而没有写明是谁的句子，两者由助手决定。写 `orders` 时按指令逐句导演，见“看着画面排演出”。
- 删除内容须经作者同意。编辑器内的助手由编辑器弹出确认，外部工具由提示词约束。
- 订阅模组只读。修改前用 `create_mod` 的 `copy_from` 复制一份。

## 编辑器内的助手

右上角的星形按钮或 `⌘J`（Windows 为 `Ctrl+J`）打开。自动识别本机的 Codex、Claude Code、Antigravity、DeepSeek Harness，也可填写 OpenAI 格式的接口。相关代码：

| 文件 | 内容 |
|---|---|
| `assistant.py` | 会话、消息、排队、撤回、接口路由 |
| `assistant_links.py` | 连接各工具与模型接口 |
| `assistant_rules.py` | 随消息送达的资料，按关键词选取专题 |
| `assistant_story.py` | 剧情模式与编辑模式、方案与大纲的确认 |
| `assistant_writer.py` | 按已确认的大纲逐章编写 |
| `assistant_reader.py` | 不带工具的单独对话；以第一次玩到的眼光通读一章并指出读不通之处 |
| `assistant_eyes.py`、`stage_picture.py` | 看着分镜排演出；把事件画成分镜 |
| `assistant_polish.py` | 润色对话：只改作者已写好的文字，逐句核对后交给 `desk-polish.js` 的窗口 |
| `assistant_memory.py` | 长期记忆：规矩与习惯 |
| `assistant_changes.py` | 记录每一步改动，支持逐条撤回 |
| `assistant_art.py`、`art_kit.py`、`comfy.py` | 立绘、表情与服装差分、人物设定图与插画、抠图 |
| `assistant_media.py`、`assistant_voice.py` | 图片与音频接口、语音输入 |
| `assistant_web.py` | 联网搜索与读取网页 |
| `assistant_tools.py` | 只在编辑器内提供的工具，包括教程与报错分析 |

剧情模式：写一句以上的剧情之前先提交方案、思路或大纲，确认后才能写入，由 `assistant_story.gate` 在代码中检查。编辑模式：按要求直接修改。

作者的话按分句理解（`assistant_rules.clauses`、`heard`）。一个分句的每个词都在词表中，才算同意、要求编写或暂缓；多出一个词，就当作意见或另一件事。因此“可以”是同意，“可以多一点冲突”不是；拿不准时只送达信息，不开始编写。

- 大纲只在三种情况下转为已确认：点击按钮，在卡片上明确同意，或点名要求编写其中的章。消息本身不改动模组：`at_hand` 只说明哪份大纲是草稿、哪些章尚未编写，确认发生在 `write_chapters` 或 `create_events` 真正执行时（`taken_as_agreed`）。
- 在卡片上同意并提出改动的，改好后再显示一次；同时写明“直接写”的除外。“先写第一章”只编写该章，“先不写”只确认大纲。
- 模组中原有的草稿不被提案覆盖：提案存入 `next`，与已确认的大纲相同，由作者采用或不采用。
- “不用大纲”“不用等我确认”“直接写”只在该分句没有提到别的事时生效。长期记忆中的规矩还须写明剧情或大纲，并且长期记忆处于开启状态。
- 词表与规则以 `test_assistant_inside.py` 开头的表为准。增改词语前先在表中写下例句与应有的结果。

消息中出现本模组的剧情线、大纲、事件、人物、物品名称时，附上种类与编号（`assistant_story.mentioned`），避免把当前打开的内容误认为所指的内容。

润色对话：不打开助手，也不产生对话记录。入口为剧本的事件菜单、多选栏、单句与选项的菜单，以及短信与企鹅动态页面。润色本句、本项或所选时按上次的程度直接开始，整个事件由作者点击开始。每次约 20 句，使用助手当前的连接，但不提供任何工具；思考强度按程度选定（校正与通顺为低，贴近原版为中），不取助手的设置。返回的文字逐句核对占位符、标签、换行、说话人与长度，不合格的保留原文。中途停止或出错后可继续处理其余句子。采用后写入一次，可撤销。

润色的依据依次为：作者填写的补充要求（按模组记住，可从助手记忆的规矩中选用）、所选程度、资料库专题“润色规范”。只有句数、说话人、占位符与标签不受补充要求影响。旁白的人称只在全部旁白都在范围内时才由“我”改为“你”。

资料库源文件位于 `tools/knowledge/`，每个文件一个专题，首行为“关于”，次行为“关键词”。`<!-- 要点 -->` 与 `<!-- 要点完 -->` 之间为动笔前必须知道的部分（写作规范为五件事与各项比例，演出为仍由编写者决定的几项，其余为情境与做法），单独送达：编辑器内由 `assistant_rules.before_writing` 送出，外部 AI 在第一次写入前收到（每次连接每类一次），也可用 `read_guide(topic="写剧情")` 一次读完。专题“演出”中的 `<!-- 守则与指令 -->` 在打包时换成 `assistant_eyes.py` 的 `RULES`，修改 `RULES` 后同样需要运行：

```sh
python3 tools/build_knowledge.py
python3 standalone/ai_guide.py --write
```

写作规范与人物卡中的比例由原版数出：十位主要人物的 302 章，以及每位人物的全部台词。标为“好”的例子逐字取自原版，标为“坏”的例子取自模型写的章节；人物卡的“原话”也逐字取自原版。改动比例须重新计数，不凭印象。给模型看的三个示例（`ai_guide.EXAMPLE`、专题“剧本格式”中的一场、“大纲写法”中的示例大纲）由 `test_ai_guide.py` 按同样的比例核对：示例写成什么样，模型就写成什么样。

## 按大纲编写

大纲确认后由编辑器逐章编写，模型只负责写文字（`assistant_writer.py`）。

- 开始方式：大纲卡片的“确认并编写”、大纲页填入的现成语句（`assistant_writer.order`）、工具 `write_chapters`。命令经 `POST /api/assistant/session` 发送：`write` 开始，`write-on` 继续，`write-again` 重写一章。当前回复结束后才开始编写。同一条回复中对同一份大纲的多次命令合并为一次，各章保留各自的要求；第二份大纲、正在其他对话中编写的大纲会被拒绝，并说明原因。
- 每一章使用一个单独的对话，不提供任何工具。`studio_chapter.material` 备齐大纲、前文、原版片段、可用的条件与篇幅；模型交回分场的剧本，过短的场只要求重写一次。
- 正文先由程序检查（无法识别的写法、缺少的选项、大纲与设定中写明而正文没有的原话和人物、场中途到了第二天却没有另起一场、旁白比例、情绪、文字习惯），再由另一个对话通读。通读的一方看不到大纲，全部意见合并为一次修改请求：最多十二处，最要紧的在前，末尾逐句列出本章的剧情，由编写者决定是否采纳。
- 写入、编排、配乐与试播由程序完成，之后由能看图的模型核对画面，见下节。每一章是一条单独的修改记录，整章撤回、整章恢复，写入后的手动修改也在其中。重写时原有的一版留在模组中，新的一版写成后才替换它，之后仍可撤回到原有的一版。事件与选项沿用原来的编号，后面的章不会失去前置。
- 每章开始前和写入前各读取一次大纲、模组与作者的规矩，窗口中尚未保存的修改计算在内；编写期间窗口自动保存。只新建了事件、还没有一句话的章视为尚未编写，正文写进这个事件。等待模型时不占用保存锁。
- 停止、断线、剩余额度不足 5% 或大纲改回草稿时停下，已写成的章与正在编写的正文保留。写入中途中断的一章整章撤出，继续时用已有的正文重新写入。
- 改动原版事件的章不在其中，由助手在对话中完成。编辑器之外的程序自己逐章编写，工具在返回中给出下一章的材料与调用。

## 看着画面排演出

写入时的编排（`studio_craft.suggest`）只认单个的词，读不懂上下文，也看不到结果，只作初稿。文字定稿后由模型导演一遍：它读正文、每句各人的坐标与朝向、程序找出的疑点与分镜，只交回指令，如“[16] 主角 站到 麦彦华 右侧”。走多远、是否转身、对之后各句的影响由程序算出，台词、说话人、选项与效果一律不动。

| 文件 | 内容 |
|---|---|
| `stage_picture.py` | 把事件画成分镜：静止的画面，以及带秒数与轨迹的动作经过；量出遮挡、出画与看不到的说话人。站位与动作的时间和编辑器的预览一致 |
| `assistant_eyes.py` | 导演读到的内容、守则（`RULES`）、指令的识别与执行、收尾时撤去使人被挡住或站出画面的指令，以及编辑器内的一次完整导演（`look`） |

- 一次导演为两轮：先看全部分镜，再看改过的几句。各个选项之后的句子与两位主角各自的句子都在其中。能够确定改法的疑点附有拟好的指令，由导演取舍。每条不能执行的指令都写明原因。
- 编辑器内由单独的、不带工具的对话完成（`assistant_reader.Talk`），使用助手当前的连接与模型，结束后不保留。对话中由 `direct_event` 进行，`wish` 为作者对演出的要求，优先于守则。按大纲编写时，每章写成后自动进行：12 句以上的章，且设置中的“核对画面”（`look`）开启、不是“仅讨论”、剩余额度充足；改动并入该章的修改记录，撤回本章时一并撤回。大纲中的演出要求、本次编写的要求与长期规矩中关于演出的部分一并交给导演（`assistant_tools.on_stage`）。停止、断线或出错只放弃这次核对，已写成的章不受影响。
- 模型思考期间，作者在窗口或文件中改过的句子保留作者的内容，指令在新的内容上重新执行一遍，再一次写入。
- 模型能否看图以连接提供的信息为准；没有说明时先发送一次，因图片被拒绝后改为只用文字，并记住该模型直到编辑器关闭。
- 编辑器外的程序自己导演。`play_event` 写 `pictures: true` 时以 MCP 图片返回分镜，附正文、守则与指令的写法（守则每次连接只送达一次）；指令写进 `suggest_staging` 的 `orders`，直接写入，返回改过的几句与现在的画面，写 `apply: false` 时只试排。方括号中的数字可以是分镜的句号，也可以是对话编号。`review_event` 的 `next` 提醒本次连接中新写的事件尚未导演。
- 不写 `pictures` 时，`play_event` 的 `places` 写明各人的横坐标与朝向，只在变化的句子给出；`doubts` 为按文字与坐标找出的疑点，不一定成立。不能看图的模型据此导演。只有要过分镜的连接，`orders` 的返回才带图片。
- 图片只在内存中，以 JPEG 字节随请求发送，每张宽 1050 像素，编辑器不写入磁盘。对话记录中只留文字。外部程序如何保存收到的图片由该程序决定，因此编辑器内的助手没有 `pictures` 参数（`studio_mcp.tools_for`）。命令行只输出文字。

## 接入外部 AI

在“工坊设置 › 外部 AI 工具”中复制安装提示词并发送给 AI，由其按本机路径完成安装。也可复制同一页的命令或配置：

- Claude Code：运行 `claude mcp add student-age-studio -- …`。
- 使用 `mcpServers` 的客户端：将 JSON 合并到客户端配置。
- Codex：粘贴到 `~/.codex/config.toml`。

启动命令固定，更新编辑器后仍然有效：

- Windows 客户端：`StudioEngine.exe --server-only --mcp`，环境变量 `STUDIO_UPDATE_MANAGED=1`。
- Mac 客户端：App 自带的 Python 运行 `update_bootstrap.py --mcp`，环境变量相同。
- 源码：`python3 -B standalone/studio_mcp.py`。

加 `--check` 自检，加 `--print-prompt` 输出安装提示词；`--mods`、`--game`、`--workshop` 指定目录。

## 工具

完整写法见 [AI使用说明.md](../AI使用说明.md)，由 `ai_guide.py` 生成。

| 类别 | 工具 |
|---|---|
| 了解 | `read_guide`、`list_mods`、`mod_overview`、`find`、`get_event`、`usages`、`play_event`、`check_mod`、`review_event` |
| 素材与人物编号 | `list_persons`、`list_assets` |
| 条件与效果 | `list_commands`、`explain_commands`、`list_switches`、`create_switch` |
| 大纲 | `get_outline`、`save_outline`（编辑器内的助手改用 `propose` 提交，由作者确认） |
| 剧情 | `create_events`、`add_lines`、`edit_line`、`set_options`、`update_event`、`order_events`、`adopt_original`、`organize_events` |
| 批量修改 | `batch_edit` |
| 演出与音乐 | `suggest_staging`、`score_event`、`set_music` |
| 其他内容 | `describe_table`、`read_table`、`save_records`、`save_person`、`save_messages`、`save_post`、`list_external_dialogues`、`create_external_dialogue`、`import_assets` |
| 模组 | `create_mod`、`backup_mod`、`json_file` |
| 删除 | `delete_lines`、`delete_event`、`delete_records` |

`suggest_staging` 与 `review_event` 依据原版的统计：`tools/build_craft.py` 读取已安装的游戏与 `tools/craft-cases.json`，写出 `standalone/craft.json`；加 `--check` 逐次留出五分之一的剧情，输出与原版的一致率和误报率（需要 numpy）。游戏更新后重新运行。

触发时机与好感要求的建议分在四处，说法一致：`craft.timed`（单个事件）、`studio_plot.climb` 与 `risen`（整条线的好感）、`studio_craft._met` 与 `_when`（已写成的事件，`_lent` 指出讲某个人物却全由别人引出的剧情线）、`studio_outline.habits`（大纲中尚未写成的章，各以一句占位的事件代入）。每条建议给出之前先在记录上试算，照做一次后不再出现同类建议。大纲的建议由 `save_outline` 与 `propose` 返回，每份大纲只说一次。`update_event`、`order_events` 改动触发时机、时间或条件后，本事件仍不妥之处写在 `problems`，附现成的调用。规律的出处与误报率由 `test_outline.Counted` 用原版表格重新计数（`STUDIO_TABLES`）。

编辑器内另有 `propose`、`write_chapters`、`direct_event`、`remember`、`show_tutorial`、`read_errors`、图片与音频生成等工具，见 `assistant_tools.py`。

全部工具说明随每次对话送达，测试限制了总长度。增加工具或参数时应同时精简现有说明。

### 对话写法

写整段剧情时用 `script`（剧本文字），在事件、`add_lines`、`create_external_dialogue` 与选项中代替 `lines`，篇幅约为逐句对象的三分之一。`studio_script.py` 只把文字读成与 `lines` 相同的对象，人物、背景与指令仍由原来的工具核对；读不懂的部分直接拒绝并说明写法，不会悄悄丢弃。

```
【背景：教室】【登场：主角 右】
放学后，教室里只剩下你和梁超杰。
梁超杰（得意，左）：周末有空吗？
周末似乎没有安排。你决定：
- 答应 【效果：好感 +5】
  梁超杰（高兴）：太好了！
- 拒绝 【结束】
  梁超杰（难过）：好吧。
【退场：梁超杰】他拎起书包挥了挥手，先走一步。
```

完整写法见专题“剧本格式”（`tools/knowledge/剧本格式.md`）。一次能看到的句子远少于原版同类时，或缺少大纲写明的选项与情绪时，工具在写入前一次说明缺少的内容，再次提交即写入（`studio_chapter.wanting`）；篇幅仍与上次相同的再退回一次，第三次写入（`sent_back`，编辑模式与作者要求短篇时除外）；没有写人物、有两人说话或有选项的家庭与学校剧情按 19 至 46 句计；写入后仍偏短的，`unfinished` 写明还差多少句、先在哪一处补写。逐句的对象写法：

```json
[
  {"speaker": "旁白", "text": "放学后，教室里只剩下你和梁超杰。", "background": "教室", "cast": {"主角": "右", "梁超杰": "中"}},
  {"speaker": "梁超杰", "text": "周末有空吗？"},
  {"speaker": "旁白", "text": "周末似乎没有安排。你决定：", "options": [
    {"text": "答应", "key": "yes", "lines": [{"speaker": "梁超杰", "text": "太好了！", "expression": "高兴"}, {"speaker": "旁白", "text": "他把周末的安排说了一遍，越说越起劲。", "effect": [[20, 1, 3, 5]]}]},
    {"text": "拒绝", "lines": [{"speaker": "梁超杰", "text": "好吧。", "expression": "难过"}]}
  ]},
  {"speaker": "旁白", "text": "他拎起书包挥了挥手，先走一步。", "exit": ["梁超杰"]}
]
```

- 开场时已在画面里的人物都在第一句登场，包括不说话的人物；中途到场、画外音与仅被提及的人物不提前登场。换背景后在场人物全部退场，须重新安排。
- 效果写在台词上，不写在选项上。表情只写此人真正有的画面（`list_assets` 的 `expressions`），配角只有一张立绘，不写表情。
- 选项的分支默认接回后续主线，`"rejoin": false` 时在分支末尾结束。`key` 供其他事件引用。
- 条件与效果中的事件、选项与台词都可以写名称，新建事件时也可以写本次的 `key`：`[3, 1, "天台的风"]`、`[3, 2, "天台的风.去看看"]`、`[3, 3, "天台的风.一句台词"]`、`[50, 100, "call"]`。事件条件、句子、选项、短信、动态与目标的写法相同；有几处同名时返回候选，不自行选择。
- 工具给出的条件与效果文字可以原样写回，如 `"「智力」达到 130"`、`"「心情」 +5"`。解析在 `studio_logic.Logic.read`，由 `condition-templates.json`、`effect-templates.json` 的 `say` 生成；`words` 为只供查找的同义词。
- 大纲的 `choices`、`people`、`rules`、`after`、`time` 写成一句话、数组或对象都能读取（`studio_outline.worded`），读不出的列入 `problems`；同一处写明的年份与年级不符时给出两种写法：大纲列入 `problems`，其他工具不写入（`studio_logic.agreed`）。用已有大纲、记录、人物、短信或动态的编号保存另一项内容时返回 `code: exists`，原内容不变。
- 大纲中的一章写成事件后保持关联。已有的事件可在 `save_outline` 中用 `link` 对应；标题与剧情线都相同的新章自动对应。`get_outline` 的 `differs` 列出事件与大纲不同的设置、选项与先后，不比较剧情梗概。以事件为准时，`save_outline` 写 `from_events: true`，一次更新各章并补上多出的事件，返回的 `compare` 列出各章台词，供核对 `plot`。
- 不让原版事件再出现，`adopt_original` 写 `off: true`；由自己的事件代替时写 `instead`，要求触发过它的原版剧情、短信与动态改等自己的事件。只覆盖事件设置，对话仍取自原版。停用自己的事件，`update_event` 写 `times: 0`。
- 选项开始小游戏时写 `minigame`：`"打架"`，或 `{"game": "打羽毛球", "level": 对手}`。胜利接 `lines`，失败接 `fail_lines`，两条都要有；`effect` 与 `fail_effect` 为胜负所得，写入时放到各支的开头。
- 选项写 `goto`、`goto_if_failed` 接到已有的一句，写编号或这句的文字，新写的分支中也可以使用。同一句可以有两个同名选项：修改原有的写 `id`，不写 `id` 的为新选项。
- 看完一项再回来选：`set_options` 的 `rejoin_to` 写提问的这句自己，各项以 `[3, -2, 该选项]` 为出现条件，另留一项离开。
- 音乐从写入的一句循环到下一个起点，只在所写的分支内生效。通常留空：剧本每场写【气氛：情绪／场面】，逐句的对象在该场第一句写 `mood`，写入新事件时由工具配乐；已有的事件用 `score_event` 补配或重配。
- 编号自动分配，对话编号为“事件编号 × 1000 + 序号”。以返回的编号为准。

### 批量修改与核对

- `batch_edit` 先返回全部改动，加 `apply=true` 才写入。`replace` 换文字，`swap` 换引用（人物、地点、背景、物品等，`mod_texts.py` 的 `SWAPS`），两者可以同时写。范围写 `storyline`、`events`、`records`；`since` 按事件的前后关系与时间判断，只改该事件之后的内容。范围之外的同类内容列在 `outside`。
- `swap` 的 `music` 与 `amounts` 单独写，范围只写 `storyline` 或 `events`。`amounts` 默认只改加的数值，不写范围时不含修改过的原版事件。
- 删除仍在使用的开关时，`delete_records` 先列出全部位置，不删除；写 `switch_as` 后各处按一直开启或一直关闭改好，不会再出现的内容一并删除，全部在一次保存中完成。只靠开关排在后面的内容改等开启它的剧情。
- `check_mod` 的 `problems` 为确定的问题，`hints` 为前后不一致之处（`mod_advice.contradictions`）：电话或称呼重复、文字与数值相反、节日与季节不符等。新增规则前先在原版数据上核对误报。
- `read_table` 的 `says` 为每条记录中编号、条件与效果的文字说明。

### 移动与试播

- `add_lines` 的 `move` 写编号数组，或 `{"from": 首句, "to": 末句}` 的一段；`after`、`before` 可以是另一个事件中的一句。演出、选项、效果、音效与出现条件一起移动，原处接好，等这些句子的条件、短信与动态随之更新。
- `play_event` 逐句给出在场的人与画面，按一种前后一致的情况播放：取决于存档的条件在首次出现时按成立计算，与之矛盾的不成立，结果写在 `assumed`。要看另一种情况，在 `choices` 中写 `assumedNote` 列出的文字；某一次判定不通过写“失败”。

## 命令行

```sh
python3 standalone/studio_cli.py --help
python3 standalone/studio_cli.py find "我的模组" --text 天台
python3 standalone/studio_cli.py get_event "我的模组" --event 1234567
python3 standalone/studio_cli.py create_events "我的模组" --events @events.json
```

命令与参数由工具声明生成，名称相同，参数中的下划线可写为短横线。数组与对象可直接写 JSON、写 `@文件`，或写 `-` 从标准输入读取。输出为 JSON，退出码 0 为成功，1 为出错。
