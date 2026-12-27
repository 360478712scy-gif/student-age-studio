# AI 工具：编辑器内的助手、MCP 与命令行

三种用法共用同一套工具（`standalone/studio_mcp.py` 声明，`studio_agent.py`、`studio_author.py`、`studio_outline.py`、`scoring.py` 实现），全部经过编辑器自身的保存流程：

- 读到的内容与编辑器一致，包括尚未保存的修改。
- 写入前核对版本。同一模组被编辑器、游戏或其他窗口改动时自动合并，不会覆盖他人的修改。
- 返回的 `problems` 是内容上的问题，不影响保存，应当接着改好。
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
| `assistant_memory.py` | 长期记忆：规矩与习惯 |
| `assistant_changes.py` | 记录每一步改动，支持逐条撤回 |
| `assistant_art.py`、`art_kit.py`、`comfy.py` | 立绘、表情与服装差分、人物设定图与插画、抠图 |
| `assistant_media.py`、`assistant_voice.py` | 图片与音频接口、语音输入 |
| `assistant_web.py` | 联网搜索与读取网页 |
| `assistant_tools.py` | 只在编辑器内提供的工具，包括教程与报错分析 |

剧情模式：写一句以上的剧情之前先提交方案、思路或大纲，确认后才能写入，由 `assistant_story.gate` 在代码中检查。编辑模式：按要求直接修改。

资料库源文件位于 `tools/knowledge/`，每个文件一个专题，首行为“关于”，次行为“关键词”。修改后运行：

```sh
python3 tools/build_knowledge.py
python3 standalone/ai_guide.py --write
```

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
| 了解 | `read_guide`、`list_mods`、`mod_overview`、`find`、`get_event`、`usages`、`play_event`、`check_mod` |
| 素材与人物编号 | `list_persons`、`list_assets` |
| 条件与效果 | `list_commands`、`explain_commands`、`list_switches`、`create_switch` |
| 大纲 | `get_outline`、`save_outline`（编辑器内的助手改用 `propose` 提交，由作者确认） |
| 剧情 | `create_events`、`add_lines`、`edit_line`、`set_options`、`update_event`、`order_events`、`adopt_original`、`organize_events` |
| 音乐 | `score_event`、`set_music` |
| 其他内容 | `describe_table`、`read_table`、`save_records`、`save_person`、`save_messages`、`save_post`、`list_external_dialogues`、`create_external_dialogue`、`import_assets` |
| 模组 | `create_mod`、`backup_mod`、`json_file` |
| 删除 | `delete_lines`、`delete_event`、`delete_records` |

编辑器内另有 `propose`、`remember`、`show_tutorial`、`read_errors`、图片与音频生成等工具，见 `assistant_tools.py`。

全部工具说明随每次对话送达，测试限制了总长度。增加工具或参数时应同时精简现有说明。

### 对话写法

```json
[
  {"speaker": "旁白", "text": "放学后，教室里只剩下两个人。", "background": "教室", "cast": {"梁超杰": "中"}},
  {"speaker": "梁超杰", "text": "周末有空吗？", "expression": "微笑"},
  {"speaker": "主角", "text": "（周末似乎没有安排。）", "options": [
    {"text": "答应", "key": "yes", "lines": [{"speaker": "梁超杰", "text": "太好了！"}], "effect": [[20, 1, 3, 5]]},
    {"text": "拒绝", "lines": [{"speaker": "梁超杰", "text": "好吧。", "expression": "失落"}]}
  ]},
  {"speaker": "旁白", "text": "上课铃响了。", "sound": "电话铃声", "exit": ["梁超杰"]}
]
```

- 开场时已在画面里的人物都在第一句登场，包括不说话的人物；中途到场、画外音与仅被提及的人物不提前登场。换背景后在场人物全部退场，须重新安排。
- 选项的分支默认接回后续主线，`"rejoin": false` 时在分支末尾结束。`key` 供后续事件的 `after_option` 引用。
- 音乐从写入的一句循环到下一个起点，只在所写的分支内生效。通常留空，写完后由 `score_event` 处理。
- 编号自动分配，对话编号为“事件编号 × 1000 + 序号”。以返回的编号为准。

## 命令行

```sh
python3 standalone/studio_cli.py --help
python3 standalone/studio_cli.py find "我的模组" --text 天台
python3 standalone/studio_cli.py get_event "我的模组" --event 1234567
python3 standalone/studio_cli.py create_events "我的模组" --events @events.json
```

命令与参数由工具声明生成，名称相同，参数中的下划线可写为短横线。数组与对象可直接写 JSON、写 `@文件`，或写 `-` 从标准输入读取。输出为 JSON，退出码 0 为成功，1 为出错。
