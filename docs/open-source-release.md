# 发布与在线更新

## 两种发布物

| 发布物 | 内容 | 位置 | 产生方式 |
|---|---|---|---|
| 完整客户端 | 编辑器、Python 运行环境与桌面窗口，Windows x64 与 Mac arm64 各一份 ZIP | GitHub Releases | `Build desktop clients`（`native-release.yml`） |
| 更新包 | 编辑器代码、图标与内置音乐，约 43 MB | `updates` 分支 | `Publish code update`（`release.yml`） |

- 两者都不含游戏的图片、字体与配置，编辑器在本机从已安装的游戏中读取。仓库的 GPL 只覆盖原创代码，第三方组件见 `THIRD_PARTY_NOTICES.md`。
- 桌面窗口（`desktop/`）、Python 与依赖库、`update_bootstrap.py`、`update-channel.json` 只随完整客户端更新。这些文件有改动时必须发布完整客户端。
- **推送到 `main` 等于发布。** `standalone/error_logs.py` 有改动即发布更新包，`.github/desktop-release.json` 有改动即构建并发布完整客户端。

## 发布步骤

1. 修改版本号：`standalone/error_logs.py` 的 `APP_VERSION`；新建 `docs/releases/v<版本号去掉小数点>.md`，例如 2.0.0 对应 `v200.md`。
2. 需要完整客户端时，修改 `.github/desktop-release.json`：`version` 与 `APP_VERSION` 一致，`platforms` 写明平台，两端都要时为 `["windows","mac"]`。只写 `windows` 时不构建 Mac 客户端。
3. 推送到其他分支，由 `Check updater` 在 Windows 与 Linux 上运行与改动有关的测试，以 Windows 的结果为准；Mac 的测试在本机运行。多组测试同时运行，未通过的一组再单独运行一次，仍未通过才算失败。同一提交在分支上通过后，合并到 `main` 时不再重复测试；没有先推送分支时，由 `Publish code update` 在 Windows 上补做，不等待 Linux。
4. 在该分支手动运行 `Build desktop clients`，不勾选“发布到 Releases”。安装包在本次运行的 Artifacts 中，下载后在真实电脑上按下文“需要真机确认”逐项检查。
5. 合并到 `main`。更新包与完整客户端分别发布，先后不定。Windows 客户端完成后立即放出，Mac 客户端完成后补入同一页面。GitHub 没有空闲的 Mac 机器时，这一步在 15 分钟后自动取消，用 `gh run rerun <运行编号> --failed` 重试，不影响其他部分。

更新包的限制写在 `app_updates.py`：压缩后不超过 64 MB，展开后不超过 128 MB，单个文件不超过 16 MB，只接受 `standalone/` 顶层的 `.py`、`.js`、`.json`、`.html`、`.css`、`.png`、`.svg`。新增其他类型的文件时，需同时修改 `app_updates.py`、`desktop/package.py`、`desktop/windows/build.ps1` 与 `tools/check_native_package.py`，`test_packaging.py` 会核对四处是否一致。

### 1.x 与 2.0 的更新清单

`updates` 分支上有两份清单，互不影响：

| 清单 | 更新包 | 读取方 |
|---|---|---|
| `latest.json` | `student-age-studio-update.zip` | 1.x 客户端。固定为最后一版 1.5.9，2.0 的发布流程不得改动 |
| `latest-2.json` | `student-age-studio-2-update.zip` | 2.x 客户端；1.5.9 仅用于提示可更新 |

- 1.5.8 及更早的客户端会在后台自动下载 `latest.json` 中的版本。2.0 写入这份清单会让全部旧用户直接换成 2.0，因此必须先发布 1.5.9，再发布 2.0。
- 1.5.9 每次启动时询问是否更新到 2.0，可勾选不再提示；“工坊设置 › 版本与反馈”中始终保留入口。
- 2.0 在“工坊设置 › 版本与反馈”中提供“回退到 1.x”，下载 `latest.json` 中的版本并在重启后使用。安装 2.0 完整客户端的用户回退后，`Updates/active.json` 的 `chosen` 记录当时的客户端版本，手动安装更新的客户端后自动失效。
- `runtimeAbi` 仍为 1：旧客户端在线更新后代码为 2.0，窗口与运行环境仍为旧版，标题栏与图标不随昼夜切换，Mac 上无法使用语音输入。2.0 引用的标准库与依赖均包含在 1.4.9.5 的 Windows 客户端中（已逐个核对模块清单），但没有在 Windows 上实际升级过。

首次发布 2.0 的顺序：

1. 将 1.5.9 推送到 `main`，等待 `Publish code update` 完成，确认 `updates` 分支的 `latest.json` 为 `v1.5.9`。
2. 将 2.0 推送到其他分支，按“发布步骤”第 3、4 步检查。
3. 将 2.0 合并到 `main`，确认 `latest-2.json` 为 `v2.0.0`，且 `latest.json` 没有变化。

## 构建 Mac 客户端

需要 Apple 芯片的 Mac 与 Xcode 命令行工具。包含系统听写组件需要 macOS 26 的 SDK；缺少时本机构建跳过该组件并给出提示，在 GitHub 上构建则报错停止。

```sh
uv python install 3.12
export STUDIO_MAC_PYTHON_ROOT="$(dirname "$(dirname "$(uv python find --managed-python 3.12)")")"
export STUDIO_MAC_DEPENDENCIES="$TMPDIR/studio-deps"
uv pip install --python "$STUDIO_MAC_PYTHON_ROOT/bin/python3.12" --target "$STUDIO_MAC_DEPENDENCIES" -r requirements.txt
export STUDIO_APP_PATH="$TMPDIR/拾光工坊.app"        # 不能是已存在的应用
python3 -B desktop/package.py
python3 -B tools/check_native_package.py "$STUDIO_APP_PATH"
ditto -c -k --sequesterRsrc --keepParent "$STUDIO_APP_PATH" StudentAgeStudio-Mac-arm64-版本.zip
```

- 依赖已在本机时无需联网，整个过程约十秒。应用约 215 MB，压缩后约 107 MB。
- 应用使用临时签名，未经 Apple 公证。从网上下载后首次打开会被系统拦截，需在“系统设置 › 隐私与安全性”中选择“仍要打开”。
- Live2D 运行库（Cubism Core）是专有组件，公开发布的客户端不包含，Mac 上的动态立绘因此显示为静态图。取得授权的文件后有两种用法：打包时用 `STUDIO_CUBISM_CORE` 指定 `libLive2DCubismCore.dylib`；或放入 `~/Library/Application Support/StudentAgeStudio/native/`，对以后的版本同样有效。Windows 使用游戏自带的 `Live2DCubismCore.dll`，无需准备。
- 源码预览不产生应用包：`python3 -B desktop/run-source.py`。

## 构建 Windows 客户端

在 Windows x64 上使用 PowerShell。首次构建会下载微软的 .NET Framework 4.8 离线安装程序，核对 SHA-256 与数字签名后放入安装包的 `prerequisites` 文件夹。

```powershell
$source = (Get-Location).Path                         # 仓库目录
$env:STUDIO_BUILD_ROOT = Join-Path $env:LOCALAPPDATA 'StudentAgeStudioBuild'
$env:STUDIO_PACKAGE_NAME = 'StudentAgeStudio-Windows-x64-版本'
$python = "$env:STUDIO_BUILD_ROOT\venv\Scripts\python.exe"
$package = Join-Path $env:STUDIO_BUILD_ROOT $env:STUDIO_PACKAGE_NAME
py -3.12 -m venv "$env:STUDIO_BUILD_ROOT\venv"
& $python -m pip install -r requirements.txt pyinstaller==6.22.3
& ./desktop/windows/build.ps1
Set-Location $source                                  # build.ps1 会切换到构建目录
& $python desktop/windows/package-notices.py
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/check_windows_launcher.ps1 -Package $package
& $python tools/check_native_package.py $package
& $python tools/check_windows_distribution.py $package
```

顺序不能调换：`package-notices.py` 生成校验清单，其后的检查会启动客户端，最后一项确认没有留下带本机路径的文件。

`desktop/windows/RepairUpdateEntry.*` 只用于修复 1.4.x 的更新入口，不放入安装包。

## 检查工具

| 工具 | 检查内容 |
|---|---|
| `tools/check_native_package.py` | 安装包内的代码与仓库一致，没有旧文件与本机路径；图标、版本号、听写组件与运行库齐全；在空的游戏目录下启动服务，读取全部界面文件，运行 AI 工具的接入自检；Mac 另检查正常退出与签名 |
| `tools/check_windows_launcher.ps1` | 启动器的运行库校验、解除下载限制与失败分类；冻结后的程序能加载窗口组件，且不缺少任何被引用的模块 |
| `tools/check_windows_distribution.py` | 上传前逐个核对文件的 SHA-256，发现清单以外的文件即报错 |
| `tools/build_update.py` | 生成更新包，核对版本号 |
| `tools/build_knowledge.py --check` | 助手资料库是否为最新 |

## 客户端的启动、退出与恢复

- 启动后自动检查更新并在后台下载。下载、清单与校验全部完成后才建立新版本目录，草稿保存成功后才切换并重启。上一版本始终保留。
- Mac 客户端 2.0.0 在更新后重启时会误判为意外退出，继续使用旧界面，下次启动又恢复旧版本。2.1.0 起，新版本首次启动改用新的地址，窗口因此载入新界面，旧客户端同样有效；已用 2.0.0 的窗口程序实际核对。
- 更新后的版本启动出错时立即恢复上一版本并重新启动；未显示界面就退出的，下次启动时恢复。也可在“工坊设置 › 版本与反馈”中手动恢复。
- 更新目录为用户数据目录下的 `Updates`，与素材缓存、模组分开。不删除历史版本，不覆盖安装目录。
- Mac：退出时先通知服务收尾，由它结束启动过的 AI 工具与 ComfyUI，6 秒内未完成则强制结束。服务意外退出时立即重新启动，页面进程被系统结束时重新载入，一分钟内最多五次；未保存的内容由草稿恢复。应用被强制结束后，服务在数秒内自行退出；此时正在读取素材或绘制立绘的子进程会先完成手头的部分。
- Windows：启动器在退出码为 42 时重新启动程序，启动失败时显示诊断窗口。所有子进程随主程序结束。
- 源码预览不安装更新。

## 验证范围

2.0 在本机（macOS 27、Apple 芯片）完成的检查：

- 用本机已有的 Python 3.12.16 与依赖打包。`check.yml`、`release.yml` 与 `native-release.yml` 中能在本机运行的步骤均按原文执行：测试、更新包、版本核对、Mac 构建与检查、更新分支的写入（使用本地仓库）、发布说明的生成（`gh` 以替身代替）。
- 打包后的应用：从压缩包解开后启动并进入总览、首次启动的设置、正常退出、强制结束、服务与页面进程意外退出、更新失败后的恢复；放入 Live2D 运行库后，主角与原版人物的动态立绘能够绘制。
- Windows：启动器以 C# 5 语法编译通过；`main.py` 不涉及窗口的部分在 Mac 上运行通过；窗口部分引用的 pywebview 接口已与 6.2.1 核对；校验清单与两个 Python 检查工具以合成的安装包运行通过。

只能在 GitHub 或真机上确认：

- `build.ps1` 与 `check_windows_launcher.ps1` 需要 Windows、PyInstaller 与 .NET Framework 编译器，修改后没有运行过，仅核对了括号、引号与引用的文件。
- 依赖的联网安装、Playwright 的浏览器、`macos-26` 运行环境、`gh` 的上传与发布权限。

需要真机确认：

- Windows：首次启动、昼夜切换时的标题栏与图标、文件夹选择、麦克风、关闭时的保存确认、在线更新与重启、`runtime` 文件夹带下载标记时的诊断窗口。
- Mac：从 Releases 下载后的首次打开与授权、麦克风权限、在线更新与重启。

`release-display.yml` 只用于整理早期 `beta-` 版本号的下载页，2.0 起不再使用。
