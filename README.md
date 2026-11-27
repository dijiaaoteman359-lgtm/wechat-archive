# 微信档案 v1.3.2

面向 Windows 的本地微信 4.x 聊天记录浏览、检索与导出工具，并附带同一套视觉语言的 Android 手机阅读版。所有读取和导出都在本机完成，不上传聊天内容，不修改微信原始数据库。

## 下载

- Windows x64 发布包、版本说明与 SHA-256：见 [GitHub Releases](https://github.com/dijiaaoteman359-lgtm/wechat-archive/releases)。

## 主要能力

- **真实数据源**：读取本机微信 4.x 的 `xwechat_files` 数据目录，自动检测最近账号；支持在设置页手动指定目录和账号。
- **聊天导出**：HTML、TXT、CSV、JSON、XLSX 五种格式；支持按会话、日期范围、每会话条数上限导出。
- **媒体归档**：HTML 导出时归档视频、缩略图和普通文件附件，使用相对路径，导出目录可整体移动。
- **聊天搜索**：跨全部会话或指定会话搜索关键词，支持日期范围和消息类型过滤，结果可导出为 HTML。
- **文件管理**：浏览导出目录，打开文件/目录，删除前再次核对路径边界。
- **统一界面**：墨色 + 骨白 + 黄铜的私密档案视觉，包含首页、聊天导出、聊天搜索、文件管理、设置和关于六个页面。
- **统一图标**：深墨底、骨白衬线 W、黄铜索引线与印章点，桌面端与 Android 端共用同一枚应用图标。
- **Android 手机版**：独立 APK，导入桌面端导出的单会话 JSON 后离线阅读与关键词检索；手机不直接读取电脑微信数据库。

## 快速开始

### 方式一：独立发布版

从 [GitHub Releases](https://github.com/dijiaaoteman359-lgtm/wechat-archive/releases) 下载 `微信档案_v1.3.2_Windows_x64.zip`，解压后双击 `微信档案.exe`。不需要安装 Python，也不需要手动安装依赖。

### 方式二：源码运行

```powershell
git clone https://github.com/dijiaaoteman359-lgtm/wechat-archive.git
cd wechat-archive
python -m pip install -r requirements-gui.txt
python -m gui.main
```

首次运行会从本机已登录的微信进程读取数据库密钥并解密数据库，耗时取决于数据量；后续读取会更快。请保持微信 PC 版处于登录状态。

### 首次配置

1. 打开「设置」。
2. 在「微信数据源」中点击「自动检测」，或手动选择 `xwechat_files` 目录。
3. 账号目录名留空时自动选择最近账号；需要固定账号时填写账号目录名。
4. 保存后回到「聊天导出」或「聊天搜索」，刷新会话即可。

原始数据库只读；导出结果写入独立时间目录，例如 `导出根目录\微信导出_20261127_134656`。

## 命令行用法

GUI 之外仍保留命令行入口，适合脚本化备份：

```powershell
python export.py -l                              # 列出会话
python export.py -f html                         # 全部会话导出 HTML
python export.py -c "群聊名称" -f html,xlsx      # 指定会话、多种格式
python export.py -s 2024-01-01 -e 2024-06-30     # 日期范围
python export.py --search "关键词"                # 跨会话搜索
python export.py -c "群聊名称" --search "关键词"   # 指定会话搜索
python export.py --dbdir "D:\path\to\xwechat_files" --account 账号目录名
```

常用参数：

| 参数 | 说明 |
|---|---|
| `-c NAME` | 指定会话（名称/微信号），可重复 |
| `-f FMT` | `html,txt,csv,json,xlsx`，逗号分隔 |
| `--search KW` | 搜索模式，不导出 |
| `-s / -e` | 起始/结束日期 `YYYY-MM-DD` |
| `--limit N` | 每会话最多消息条数 |
| `-o DIR` | 输出目录 |
| `-l` | 只列出会话 |
| `--dbdir PATH` | 微信数据目录 |
| `--account NAME` | 指定账号 |

## 本次联调实测

以下数据来自本次构建机的只读联调，不代表所有账号的固定结果：

| 项目 | 结果 |
|---|---|
| 真实会话总数 | 211 |
| 真实消息总数 | 315,947 |
| GUI 真实会话加载 | 211 个会话，约 0.5 秒 |
| 真实搜索 | 单会话 1 条消息，命中 1 条，扫描 1 条 |
| 真实 HTML + TXT 导出 | 1 个会话、1 条消息，索引/文件/目录归档成功 |
| GUI 真实导出页 | 1 个会话完成，统计为 done=1 |
| GUI 真实搜索页 | 命中 1 条，状态 `SEARCH_DONE` |

## Android 手机版

手机版工程位于 `mobile_android/`，包名 `com.localarchive.wechat`，应用名「微信档案」。它与桌面端共用墨黑、骨白、黄铜、衬线标题和细边框语言，但功能边界不同：

- 不直接读取手机或电脑的微信数据库，不要求登录；
- 从桌面端「聊天导出」选择 JSON 格式导出单会话；
- 手机端通过系统文件选择器导入 JSON，复制到应用私有目录；
- 支持多档案、只读 transcript（发送者/时间/内容）、关键词检索与删除；
- 不联网、不上传、不发送消息、不做云端同步。

构建 APK：

```powershell
$env:JAVA_HOME = "<JDK17安装目录>"
cd mobile_android
& "$env:USERPROFILE\.gradle\wrapper\dists\gradle-8.7-bin\<hash>\gradle-8.7\bin\gradle.bat" assembleRelease --no-daemon
```

产物为 `app\build\outputs\apk\release\app-release.apk`；本地演示包使用 debug 签名，可直接侧载安装。当前构建使用 `compileSdk 34`、`minSdk 26`、`targetSdk 34`。

## 目录结构

```text
重制版/
├── gui/
│   ├── main.py                  # GUI 入口、字体/图标、真实工厂注入
│   ├── main_window.py           # 主窗口、侧栏导航、关闭协调
│   ├── theme.py                 # 全局主题
│   ├── config.py                # QSettings 配置
│   ├── version.py               # 版本信息
│   ├── data_source/
│   │   ├── protocol.py          # 数据源协议与诊断
│   │   ├── fake.py              # 测试用 Fake 数据源
│   │   └── real.py              # 真实 WeChatDB 薄适配层
│   ├── pages/                   # 首页、导出、搜索、文件、设置、关于
│   └── workers/                 # 会话加载、搜索、导出 Worker
├── export.py                    # 命令行导出/搜索入口
├── search.py                    # 搜索核心
├── exporters/                   # XLSX 与媒体归档
├── assets/                      # 应用图标与界面辅助图标
├── mobile_android/              # Android 手机阅读版（原生 Java，无 AndroidX）
├── tests/                       # 29 个独立验收脚本与全量回归入口
├── docs/                        # 使用说明、变更记录、分析资料与验收记录
├── scripts/                     # 依赖安装与一键导出入口
├── packaging/                   # PyInstaller 配置与版本资源
├── requirements.txt             # 命令行运行依赖（含 wechatauto-replica）
├── requirements-gui.txt         # GUI 运行依赖
└── requirements-dev.txt         # 测试依赖（含 openpyxl）
```

> 公开仓库不提交本地第三方目录 `wechatauto/`；运行 `python -m pip install -r requirements.txt` 后由 `wechatauto-replica` 包提供。

## 开发与测试

构建环境为 Python 3.11.6、PySide6 6.12.0、Windows 11。

```powershell
git clone https://github.com/dijiaaoteman359-lgtm/wechat-archive.git
cd wechat-archive
python -m pip install -r requirements-dev.txt

$env:QT_QPA_PLATFORM = "offscreen"
$env:GUI_TEST_MODE = "1"
python tests\_test_gui_e4_lifecycle.py
python tests\_test_gui_export.py
python tests\_test_gui_search.py
python tests\_test_real_export_worker.py
python tests\_test_gui_real_source.py
```

一键跑完 29 个脚本：

```powershell
powershell -ExecutionPolicy Bypass -File .\tests\run_all.ps1
```

v1.3.2 全量回归日志保存在 `reports\test_run_v1.3.2_wechat_archive.log`：29 个测试脚本退出码均为 0，全部通过。测试使用 FakeDB 时不会读取或修改真实微信数据库；真实联调只做只读取数。

## 打包

```powershell
cd wechat-archive
.venv-build\Scripts\pyinstaller.exe -y --clean packaging\WeChatExportTool.spec
```

输出目录为 `dist\微信档案\`，可直接压缩为发布 ZIP。`packaging\WeChatExportTool.spec` 已按新目录结构调整 `project_root`、文档与版本资源的路径。

## 数据与安全边界

- 只读取本机已登录微信的本地数据库；不向任何服务器上传聊天内容。
- 不修改微信原始数据库、原始附件或微信配置。
- 导出写入独立目录；成功后才把 `.partial` 临时目录替换为正式目录。
- 数据库密钥只在本机内存中使用；工具不提供账号登录、发送消息或云同步能力。
- `wechatauto` 依赖通过读取微信进程内存获取数据库密钥，仅适用于导出用户自己的数据。请遵守微信软件许可协议和当地法律法规。

## 已知限制

- 只支持微信 4.x（`xwechat_files`），不支持微信 3.x。
- 微信升级可能改变数据库结构，导致密钥/读取逻辑失效。
- 老附件可能已被微信清理，媒体归档命中率不保证 100%。
- 不支持语音转码、图片解密、动画表情、群成员列表、朋友圈。
- 搜索为 Python 内存子串匹配，不支持正则、分词或云端索引。
- 本工具面向个人本地备份，不适合作为公开分发的通用软件。

## 许可证

本项目自研代码采用 MIT License（见根目录 `LICENSE`）。

第三方依赖 [wechatauto-replica](https://pypi.org/project/wechatauto-replica/) v1.2.9（作者：fanyuantaier）采用 Apache-2.0；许可证随 PyPI 包分发，版本信息见上方链接。

## 免责声明

本工具仅用于个人备份和学习研究。使用者需自行遵守微信软件许可协议及当地法律法规。
