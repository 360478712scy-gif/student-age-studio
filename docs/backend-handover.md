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
- 后端直接合并（`force`）只用于纯正文修改，并带上窗口读取时的 `seen`。
- 一边删除、另一边已改过内容的句子会保留。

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
| `extract_*.py`、`gameplay_features.py`、`portraits.py`、`preview_ui.py` | 从已安装的游戏读取配置、立绘、界面素材并缓存 |
| `studio_*.py`、`scoring.py` | AI 工具：读写剧情、大纲、配乐 |
| `assistant*.py`、`art_kit.py`、`comfy.py` | 编辑器内的助手 |

只随模组保存、不进入游戏的内容放在 `StudentAgeStudio/`：`event-folders.json` 剧情线、`event-notes.json` 状态与备注、`outlines.json` 大纲、`audio-cues.json` 音乐范围、`editor-state.json` 顺序与前提。发布时不上传前三项。

## 未完成

按重要程度排列。

1. **界面布局与操作**（作者在试用中提出，排在第一版发布之后）。问题是控件逐个堆放，没有按编辑步骤组织，空白多、对齐差。
   - 剧本舞台下方的“走向”：选项卡片把文字、去向、三个添加按钮上下堆叠，限时与显示数量另占一大片。建议每个选项占一行，序号、文字、去向左右对齐，条件、判定、效果收为行尾标记，点击后在该行下方展开；末尾保留一个空行，直接输入即新建选项；限时与显示数量移到标题行。
   - “效果”：未添加内容时大片空白。建议直接列出常用效果，点选即添加；说明文字移到标题旁。
   - 谈判卡牌页：点数、附加状态散在卡面下方，卡面上的输入框是深色方块。建议全部在卡面对应位置直接编辑。
   - 其余页面按同一标准逐页检查。
2. **真机验证**
   - Windows：窗口、麦克风、文件选择、在线更新、1.x 升级到 2.0 与回退。现有结果全部来自 macOS 与两种浏览器内核，更新与回退只在 Mac 上以源码方式实际走通。
   - Mac：从网上下载后的首次打开与麦克风授权。
3. **AI 工具**：Codex 全流程与 Antigravity 短对话已实测。Claude Code 需登录后再测；图片与声音生成、真人录音没有测过。查“寒暑假”等可选值时 `commands` 搜不到，建议把可选值的文字纳入搜索。
4. **同时编辑**：两边改过同一段文字时，另一版存于用户数据目录的 `Versions`，可在保存明细中取回。价格、条件、说话人等非文字字段两边都改时，仍以后保存的为准，没有提示。
5. **配乐**：`python3 tools/build_music.py --check`（需要 numpy）的逐次留出结果为每处起点首选 39%、前三 67%，其余多为同类气氛下的两可选择。场中换曲的位置约一半与原版一致。用“必选事件按钮”“新回合开始时”触发的人物剧情被归为日常事件而不配乐。
6. **大纲自查**：章节只在一个回合成立又要求较高好感时没有提示，好感不足会错过整条剧情线。
7. **百万字模组**：服务常驻内存约 740 MB，`talk_segments` 可改为保留编码后的字节。

## 已知限制

- 没有 Live2D 运行库或显卡不可用时，动态立绘以静态图加呼吸显示。源码方式运行时用环境变量 `STUDIO_CUBISM_CORE` 指向运行库，见 `standalone/native/README.md`。
- 预览的条件判定只能依据本次播放经过的内容，属性、好感等以预览菜单中的设置为准。
- 平滑的画面过渡需要 WebView2 或 Safari 18 以上，较旧的系统直接切换。
