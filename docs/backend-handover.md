# 后端交接

供接手的开发者或 AI 使用。先读完“规矩”，再从“未完成”里挑一项动手。界面规范见 [ui-language.md](ui-language.md)，AI 工具见 [ai-tools.md](ai-tools.md)。

## 规矩

- 不得为测试复制原项目、游戏安装、模组或游戏资源；不得写入游戏文件夹、真实存档或正式模组。测试使用合成的小模组和独立目录。
- 保存不得拒绝、退回或丢弃内容。写不进去的部分留作草稿并重试；内容上的问题只作提示。
- AI 助手没有作者许可不能删除任何内容，检查写在代码里（`assistant_changes.py`、`assistant.before_write`），不依赖提示词。
- 用户可见的文字遵守 ui-language.md 的“文字”一节，不露出表名、字段名与英文报错。
- 提交与推送须经作者同意；“推送”表示发布。

## 运行与测试

```sh
python3 -B standalone/server.py                         # 启动，输出带令牌的本机地址
python3 -B -m unittest discover -s standalone/tests     # Python 测试
node standalone/tests/run.cjs [名称片段]                 # 界面测试，需要 PLAYWRIGHT_MODULE
python3 tools/build_knowledge.py --check                # 资料库是否已重新打包
```

隔离运行：`STUDIO_USER_DATA_ROOT`、`STUDIO_CACHE_ROOT`、`STUDIO_BACKUP_ROOT` 指向临时目录，启动参数 `--mods`、`--game`、`--workshop` 指定文件夹。

并发保存的加压测试：`TWO_WINDOWS_PAIRS=6 TWO_WINDOWS_LINES=40 node standalone/tests/two-windows.cjs`；选项、删除、移动、撤销与改号见 `two-windows-edits.cjs`；`story-merge.cjs` 用 `STORY_MERGE_SEEDS` 增加随机合并的组数。改动保存、合并或编号相关的代码后应多跑几次，这里的问题只与时序有关，单次通过不能说明问题。

## 保存与合并的约定

- 窗口的版本号（`S.revision`）只有在窗口确实读到那一版内容后才能前进。向后端确认时带上对话底稿的 `generation`，以 `unchangedStory` 为准，不能只看版本号。
- 保存前会整理编号，需要重来时先退回整理（`app.js` 的 `untidy`），再接上别处的修改。整理时腾出的号码可能已被作者新写的句子占用。
- 尚未保存的新行，编号与别处的改号无关：合并时先挪到临时编号，别处的改号铺完后再放回。
- 自动补上的“确定”不是作者的内容，与别处新增的选项冲突时让位。
- 对话的先后按整串合并：主线、每个选项和其他去向各为一串，合并后重新接上，不逐句比较“下一句”。
- 未保存的改号先退回原编号再接别处的修改，接好后再改一次；草稿也按原编号记录，改号单独记。
- 撤销记录按已保存内容的编号比较；新编号避开已保存内容中的全部编号。
- 按大纲新建事件、更新事件设置（`/api/outline-events`）时后端只算出内容，不写文件，尚未保存的修改也计算在内；由窗口的 `layWritten` 写进剧本，与大纲、剧情线的改动用 `where.join` 连成一步撤销。
- 后端直接合并（`force`）只用于纯正文修改，并带上窗口读取时的 `seen`。
- 一边删除、另一边已改过内容的句子会保留。
- 改号后，其他窗口尚未保存的行与撤销记录仍写着原编号。`record_ids.py` 按次序记下每次改动（`GET /api/ids/moves`），窗口读到新内容时据此换号（`desk-store.js` 的 `follow`、`carry`）；行内引用的编号由 `POST /api/ids/loose` 改写。保存时带上已读到第几次改动（`moves`），落后时后端返回 `follow`，窗口换好编号再写。
- 恢复原版事件时，句子以 `replacements` 中的 `native` 标记，原版有的一律按此处理，包括从未改过的和以前删除的；缺少标记的会被当作作者的句子删除，在游戏中变为空白。
- 删除事件时，仍被其他事件用到的句子保留（`event_ownership.still_used`）。删除记录中的编号若已有实际内容，视为重新写入的句子（`server.tombstones`）。
- 改号时一并移动由编号推出的内容：事件的对话与选项、动态的评论、人物的表情与恋爱内容，以及结局中依次播放的全部段落。结局只能移到连续的空编号，或与段数相同的另一个结局互换。

## 分工

| 文件 | 内容 |
|---|---|
| `server.py` | HTTP 路由、模组读取、单表保存、事件归属、版本号 |
| `save_all.py` | 全部页面一次保存：逐表合并、剧情与编号、失败的部分单独返回 |
| `bench_api.py` | 各页面取数、引用位置、事件关系、草稿 |
| `talk_segments.py`、`original_dialogue.py` | 大模组的对话分段、原版对话库 |
| `record_ids.py` | 编号分配与改号，改号时同步全部引用 |
| `mod_check.py`、`config_doctor.py` | 模组检查、配置文件修复 |
| `mod_merge.py`、`workshop_publish.py`、`backups.py` | 合并模组、发布、备份 |
| `app_updates.py`、`update_bootstrap.py` | 在线更新：下载、校验、启用与回退。已下载且完整的版本直接使用，中断的下载一天后清理 |
| `extract_*.py`、`gameplay_features.py`、`portraits.py`、`preview_ui.py` | 从已安装的游戏读取配置、立绘、界面素材并缓存 |
| `studio_*.py`、`scoring.py` | AI 工具：读写剧情、大纲、配乐，见 [ai-tools.md](ai-tools.md) |
| `craft.py`、`craft.json`、`studio_craft.py` | 原版的演出、表情、效果与时机规律，由 `tools/build_craft.py` 从已安装的游戏算出；编排站位与对照检查都以此为据 |
| `studio_finish.py`、`studio_chapter.py` | 新写事件的编排、配乐与试播；一章所需的材料、篇幅与文字习惯。均不依赖助手，编辑器外的程序同样使用 |
| `stage_picture.py`、`assistant_eyes.py` | 把事件画成分镜；看着分镜排演出的守则与指令，编辑器内的助手与外部程序共用，见 [ai-tools.md](ai-tools.md) |
| `event_callers.py` | 没有自身触发时机的事件由哪里引出，供事件页、模组检查与 AI 工具共用 |
| `mod_advice.py`、`mod_texts.py`、`studio_batch.py` | 检查结果的修复办法；改名、替换称呼、推迟剧情线、换曲、调整数值等成批修改 |
| `studio_script.py` | 把剧本文字读成与 `lines` 相同的对象，见 [ai-tools.md](ai-tools.md) |
| `assistant*.py`、`art_kit.py`、`comfy.py` | 编辑器内的助手，其中 `assistant_writer.py` 按大纲逐章编写，`assistant_reader.py` 负责通读 |

助手的对话存于用户数据目录的 `Assistant/sessions/`，每个对话记有所属模组的编号与名称。`overview` 返回全部模组的对话，当前模组在前；窗口按 `home` 分成“当前模组”与“其他模组”，打开后者时先切换模组再读取对话，避免助手修改的不是眼前的模组。模组编号由路径算出，文件夹改名或移动后按名称认回（`Assistant._follow`）；模组已不存在的对话只能查看。认回后，仅用于该模组的规矩随之改记新编号，此前回复的修改仍可撤回（`Assistant.place`）。

按大纲编写的一次运行是对话中的一个 `write` 项，不另存文件。`rows` 每章一行：`state` 为 wait、write、try、read、mend、ask、put、look、done 或 gone；`text` 为尚未写入模组的正文，每次收到回复即保存，写入后删去；`turn` 指向模组中这一版的修改记录，`below` 为它替换掉的各版，`ahead` 为撤回后可以恢复的各版，`open` 为正在写入的一版。撤回与恢复总是针对整章（`assistant_changes.whole`、`assistant_writer.turned`），那里已是另一段内容时拒绝并说明原因；尚未写成的重写记在 `again`。核对画面（`look`）在该章已写成并记入磁盘之后进行，改动写进同一条记录，结果记在该行的 `look`。修改记录先于改动写入磁盘，写入中途中断时据此整章撤出（`half`）。各状态对应的文字与按钮列在 `assistant_writer.py` 开头。运行期间产生的工具项与修改项带 `of`，值为该 `write` 项的 `id`，窗口把它们收进同一张卡片。启动时仍为 run 的运行改为 stop，正文保留，由作者继续。撤回一章不改动大纲中的 `link`，重写时沿用原编号，等待这一章的后续章不受影响。

看画面与通读所用的对话不作保留，图片不写入磁盘（`assistant_reader.Talk`）：Claude Code 不保存会话，Codex 使用临时会话，Antigravity 的记录由 `assistant_links.forget` 在结束时按编号清除，中途退出留下的在下次启动时由 `leftovers` 清除。对话记录中只留一行文字。

台上人物的推演有三处。预览（`scene.js` 的 `apply`）照游戏代码逐步执行；`craft.Stage` 供编排与检查使用，两者在原版全部对话上逐句一致，改动一处须同步另一处。窗口与服务端各有一份的规则还有：时间条件（`desk-store.js` 与 `studio_logic.py` 的 `TIME`，由 `test_calendar_alike.py` 对照）、可选服装（`app.js` 与 `outfits.py`）。分镜所用的 `stage_picture.Stage` 继承 `craft.Stage`，补上大小、服装、前后次序与动作的时间，时间与曲线取自 `scene.js` 与 `scene-motion.js`。`studio_stage.Scene` 供写入时判断是否缺少登场：没有登场而直接说话或动作的人，`side` 为空，`lands` 是游戏实际显示的位置。

服装由登场时决定：妈妈与爸爸看当时的背景，其余人看本事件第一个有服装的背景。登场那一句指定的服装整个事件有效；在台上换的，只有动态立绘的人物记得，静态立绘退场或换场后恢复默认。静态立绘换装后用“原文件名_服装名”的图，只限服装表列出的人物（`scene.js` 的 `dressedName`、`stage_picture.Picture._ways`）。人物可选的服装由原版服装表 `ClothTypeCfg` 与模组自己的服装名称、表情图片合成，立绘文件数组的序号不是服装；中文名称与各学段能否穿着见 `outfits.py`，窗口的 `app.js` `outfits` 使用同样的规则，改动须同步。主角只能穿服装表里的，写入其余编号会使游戏出错。接续事件沿用同一个对话窗口，背景、人物、换过的服装与音乐都延续，只有事件的默认服装重新决定（`scene.js` 的 `carried`）。未指定学段时，预览按事件最早可能出现的回合取学段，原版各事件的回合由 `craft.first_rounds` 算出，随模组送到窗口（`nativeRounds`）。陈心慈与谢辰晖初一才认识，两人的事件不早于初一，自身时间条件只在小学的除外。推算规则在 `craft.begins` 与 `app.js` 的 `firstRound` 中各有一份，改动须同步。

句子的排列有两种。选择对话的窗口与 AI 工具按剧本的读法（`original_dialogue.read_in_order`）：选项的一支读完再读下一支，最后是汇合后的句子。剧情页按 `editor-state.json` 的 `order`，用对话夹写的分支与前者一致，没有对话夹的沿第一支走到底，其余分支排在后面（`app.js` 的 `graphOrder`）。

用户设置、模组设置、界面状态、游戏位置、备份位置与备份设置、助手设置与密钥、被替换的内容、播放器设置由 `user_preferences` 读取，写入前经 `latest`：内容损坏的另存为 `.damaged`，无法打开的改名保留，两者都不可行时不写入并说明原因。备份设置无法读取时不自动清理旧备份。

只随模组保存、不进入游戏的内容放在 `StudentAgeStudio/`：`event-folders.json` 剧情线、`event-notes.json` 状态与备注、`outlines.json` 大纲（`link` 为写成的事件，`marks` 为作者标记的写到哪一段、哪一句，两项均不交给助手；`helped` 表示助手参与过，此时才在标题栏显示“确认大纲”）、`audio-cues.json` 音乐范围、`editor-state.json` 顺序与前提。发布时不上传前三项与 `library-imports.json`（内含素材在本机的原路径）。`workshop.json` 等三个文件记录所关联的工坊条目，不随副本与合并带走。

原版表格由 `extract_catalog.py` 读入缓存，末尾的 `cfgBundles` 记录读自哪些文件。游戏更新或增减扩展内容后 `StudioStore.catalog_outdated` 为真，下次启动、AI 工具首次使用或点击“重新读取”时重新读取；新表格读不出时继续使用原有的。

## 未完成

按重要程度排列。

1. **真机验证**
   - Windows：窗口、麦克风、文件选择、在线更新、1.x 升级到 2.0 与回退。现有结果全部来自 macOS 与两种浏览器内核，更新与回退只在 Mac 上以源码方式实际走通。
   - Mac：从网上下载后的首次打开与麦克风授权。
   - 游戏内：所有规则出自反编译代码与原版数据，没有在运行中的游戏里逐项验证。
2. **AI 工具**：Codex 全流程与 Antigravity 短对话已实测。Claude Code 需登录后再测；图片与声音生成、真人录音没有测过。
3. **同时编辑**：一个窗口改过并已保存的内容，在另一个窗口删除时直接删除，不提示。两边改过同一段文字时，另一版存于用户数据目录的 `Versions`，可在保存明细中取回。价格、条件、说话人等非文字字段两边都改时，仍以后保存的为准，没有提示。
4. **大纲**：修改原版事件的章节按“手动编写”时仍会立即保存，且不是一步撤销。章节只在一个回合成立又要求较高好感时，由 `save_outline`、`propose` 的建议与 `review_event` 指出，大纲页的自查不提示。
5. **结局**：选项的各支段落由工具写入时会互相隔开；此前写成、一前一后连续播放的结局，由模组检查逐段指出，需作者决定是否有意在此汇合。
6. **配乐**：`python3 tools/build_music.py --check`（需要 numpy）的逐次留出结果为每处起点首选 39%、前三 67%，其余多为同类气氛下的两可选择。场中换曲的位置约一半与原版一致。用“必选事件按钮”“新回合开始时”触发的人物剧情被归为日常事件而不配乐。
7. **百万字模组**：服务常驻内存约 740 MB，`talk_segments` 可改为保留编码后的字节。
8. **看着画面排演出**：换装后被指令提前退场、又在同一场回来的人物恢复默认服装；另一种选择之后位置不同的“走近”不执行，只说明原因；“众人”的动作只有一部分人能做时算作完成；程序读不懂表格与 JSON 形式的指令，会请模型重写一次。
9. **AI 工具的提示**：剧本里的选项须与大纲逐字一致。
10. **发布包**：`tools/bundle_windows_netfx.py` 附带的说明页为英文。
11. **预览与原版的细小差别**：背景按学段替换时不看其附加条件（原版只有 205061、205081 两张带条件）；在台上更换发型（3014）后再次登场的服装、接续事件以黑场开头且有人登场时的服装，均只对照了代码，没有实测。
12. **按大纲编写**：收获写成“获得旧伞一把”等不带“获得物品：”的说法时不能识别，正文漏写也不会提示。
13. **尚未复查的部分**：`portrait_motion.py` 与 `native_portraits.py` 的模型计算、插件模式（`plugin_mode.py`）、原版模式下的人物页，以及从备份文件夹手动恢复的过程。

## 已知限制

- 没有 Live2D 运行库或显卡不可用时，动态立绘以静态图加呼吸显示。源码方式运行时用环境变量 `STUDIO_CUBISM_CORE` 指向运行库，见 `standalone/native/README.md`。
- 预览的条件判定依据本次播放经过的内容、所选的主角性别与学段，以及事件自身的时间条件；属性、好感等以预览菜单中的设置为准。
- 平滑的画面过渡需要 WebView2 或 Safari 18 以上，较旧的系统直接切换。
- Windows 上模组与文件名都很长时，备份路径可能超过系统允许的 260 个字符，该文件不会备份成功。
