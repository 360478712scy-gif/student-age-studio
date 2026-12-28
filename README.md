# 拾光工坊 2.1 · StudentAge Studio

《学生时代》的独立模组编辑器。剧情在舞台上直接编写，人物、物品、手机、玩法、结局等内容各有专门的页面，并内置可读写模组的 AI 助手。

模组与素材均在本机处理。使用 AI 助手时，对话内容与排演出所用的分镜图会发送给所选择的 AI 工具或模型接口。

## 下载

在 [Releases](https://github.com/360478712scy-gif/student-age-studio/releases) 下载对应系统的压缩包：

- **Windows 10 / 11（64 位）**：`StudentAgeStudio-Windows-x64-版本.zip`，完整解压后打开“拾光工坊.exe”。需要 WebView2 Runtime，多数系统已自带。
- **Mac（Apple 芯片，macOS 14 及以上）**：`StudentAgeStudio-Mac-arm64-版本.zip`，解压后将“拾光工坊.app”拖入“应用程序”。目前未经 Apple 公证，首次打开被拦截时，在“系统设置 › 隐私与安全性”中选择“仍要打开”。

客户端自带运行环境，无需安装 Python。首次启动时自动查找游戏与模组文件夹，确认后即可使用。请勿将编辑器解压到游戏的模组文件夹内，否则游戏会将其当作模组读取。

## 主要功能

- **剧情**：在舞台上编写对话、安排立绘与动作；剧情线视图显示各事件的先后关系，支持选项、条件分支与成功判定，预览的画面与操作同原版一致。
- **大纲**：规划各章的触发条件、剧情与走向，可手写、粘贴或由助手起草；编写对话时在剧本旁对照细纲，逐段标记进度。
- **润色**：只修改已写好的文字，分校正、通顺、贴近原版三种程度，逐句决定是否采用。
- **各类内容**：人物、短信、企鹅动态、新闻、物品、商店、行动、探索、小游戏、约会、结局等 40 余个页面，按游戏内的样子编辑和预览。
- **保存**：一次保存全部页面的修改。同一模组被其他窗口、游戏或 AI 工具改动时自动合并；未能写入的内容保留为草稿，重新打开后恢复。
- **AI 助手**：自动识别本机的 Codex、Claude Code、Antigravity、DeepSeek Harness，也可填写 OpenAI 格式的模型接口。可规划大纲并按大纲逐章编写，按原版规律安排站位、表情与效果，再看着分镜画面逐句调整演出；也可配乐、制作素材、检查模组，记住长期要求；每一步改动均可查看和撤回，删除内容须经确认。
- **引导**：每个页面配有操作引导，可随时从右上角重新打开。
- **检查与备份**：检查断开的对话、失效的引用和不会触发的事件；打开模组前可自动备份。

## 从源码运行

需要 Python 3.12 及以上。Windows 桌面窗口另需 WebView2 Runtime，Mac 桌面窗口需要 Xcode 命令行工具。

```sh
python -m venv .venv
# 激活 .venv 后：
python -m pip install -r requirements.txt
python -B standalone/server.py
```

启动后输出仅供本机访问的地址，其中包含本次会话的令牌，请勿分享给他人。

桌面窗口：Mac 运行 `python -B desktop/run-source.py`，Windows 运行 `python -B desktop/windows/main.py`。

公开源码不包含游戏的图片、字体、配置与 Live2D SDK，编辑器在本机从已安装的游戏中读取。相关说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 供外部 AI 工具使用

编辑器以外的 AI 工具可通过 MCP 或命令行读写模组。在“工坊设置 › 外部 AI 工具”中复制安装提示词并发送给 AI 工具，即可由其完成安装。工具清单与写法见 [docs/ai-tools.md](docs/ai-tools.md)。

## 更新

启动后自动检查更新，也可在“工坊设置 › 版本与反馈”中手动检查。下载完成后选择“保存并重启”。新版本无法启动时自动恢复上一版本，也可手动恢复。更新只替换编辑器程序，不改动模组、缓存与原安装文件夹。

桌面窗口、运行环境等变化需要下载完整客户端，发布说明中会注明。

## 参与开发

采用 GPL-3.0-only 许可，分发修改版本时须遵守其要求，见 [LICENSE](LICENSE)。界面规范见 [docs/ui-language.md](docs/ui-language.md)，发布流程见 [docs/open-source-release.md](docs/open-source-release.md)。

提交前运行全部检查：

```sh
python -B -m unittest discover -s standalone/tests
node standalone/tests/run.cjs
```

涉及界面的检查需要安装 Playwright，并将其路径写入环境变量 `PLAYWRIGHT_MODULE`；未设置时跳过这部分检查。

Fork 后请将 `standalone/update-channel.json` 改为自己的仓库。请勿提交游戏数据、他人模组、本机路径、缓存与密钥。

## 反馈

QQ 群 1121725122，邮箱 360478712scy@gmail.com。反馈问题时请说明版本、系统与操作步骤，并附上“工坊设置 › 存储与备份”中的错误日志。
