# 微信聊天记录导出助手

独立 Windows 微信 4.x 聊天记录导出与检索工具，支持 5 种格式导出、视频/文件自动归档、全文关键词搜索。

## 核心功能

### 导出
- HTML（微信气泡风格，内嵌视频播放器和文件下载链接）
- XLSX（多 Sheet、流式写入、超长文本自动分段）
- TXT / CSV / JSON

### 媒体归档
- 自动复制本地视频 MP4 和缩略图
- 自动复制普通文件附件（docx/pdf/exe 等）
- HTML 使用相对路径引用，整个导出目录可移动

### 搜索
- 跨全部会话关键词搜索
- 指定会话搜索
- 时间范围过滤、消息类型过滤
- HTML 结果页，关键词高亮

## 实测数据

| 指标 | 数值 |
|------|------|
| 会话总数 | 199 |
| 消息总数 | 300,987 |
| 单会话最大消息数 | 75,939 |
| 跨会话搜索耗时 | 41.5 秒（30 万条全量扫描） |
| XLSX 导出 | 支持 10 万+ 条消息 |

## 环境要求

- Windows 10/11
- Python 3.13.16（已验证）；更低版本未经完整验证，wechatauto-replica 要求 Python 3.9+
- 微信 4.x（xwechat_files 目录结构）
- 微信需处于登录状态

## 安装

### 普通用户

双击 `安装依赖.bat`，或手动执行：

```powershell
python -m pip install -r requirements.txt
```

运行时依赖（已固定版本）：
- xlsxwriter==3.3.0
- zstandard==0.25.0
- cryptography==50.0.2
- colorama==0.4.6

### 开发测试环境

如需运行自动化测试，额外安装：

```powershell
python -m pip install -r requirements-dev.txt
```

这会在运行时依赖基础上额外安装 openpyxl==3.1.5（测试用，读回 XLSX 验证导出结果）。

## 使用方法

### 导出全部会话为 HTML
```powershell
python export.py -f html
```

### 导出单个会话为 XLSX
```powershell
python export.py -c "群聊名称" -f xlsx
```

### 同时导出多种格式
```powershell
python export.py -c "群聊名称" -f html,xlsx,txt
```

### 跨会话搜索关键词
```powershell
python export.py --search "关键词"
```

### 指定会话搜索
```powershell
python export.py -c "群聊名称" --search "关键词"
```

### 按时间范围搜索
```powershell
python export.py --search "关键词" -s 2026-01-01 -e 2026-06-30
```

## 命令行参数

| 参数 | 说明 |
|------|------|
| `-c NAME` | 指定会话（名称/微信号），可多次指定 |
| `-f FMT` | 导出格式：html,txt,csv,json,xlsx |
| `--search KW` | 搜索模式（不导出，只搜索） |
| `-s DATE` | 起始日期 YYYY-MM-DD |
| `-e DATE` | 结束日期 YYYY-MM-DD |
| `--limit N` | 每会话最多消息条数 |
| `-o DIR` | 输出目录 |
| `-l` | 只列出会话 |
| `--dbdir PATH` | 微信数据目录 |
| `--account NAME` | 指定账号 |

## 目录结构

```
重制版/
├── export.py                 # 主程序（导出 + 搜索入口）
├── search.py                 # v1.1 搜索模块
├── requirements.txt           # 运行时依赖
├── requirements-dev.txt       # 开发测试依赖（含 openpyxl）
├── 安装依赖.bat               # 一键安装运行时依赖
├── 一键导出.bat
├── wechatauto/               # 微信数据库读取（第三方）
├── exporters/
│   ├── media_archiver.py     # 视频和文件归档
│   └── xlsx_exporter.py       # XLSX 导出
├── analysis/                 # 技术研究和验收报告
├── _test_*.py                # 自动化测试脚本
└── 导出结果/                 # 输出目录
```

## 已知限制

- 只支持微信 4.x（xwechat_files），不支持 3.x
- 老附件可能被微信清理，命中率约 60-70%
- 不支持语音转码、图片解密、动画表情
- 搜索是 Python 内存子串匹配，不支持正则和分词
- 不导出群成员列表、朋友圈

## 第三方依赖

本项目使用 [wechatauto-replica](https://pypi.org/project/wechatauto-replica/) v1.2.9（作者：fanyuantaier）来读取微信本地数据库。

- 许可证：Apache-2.0
- 许可证文件：`wechatauto/LICENSE`
- 该依赖通过读取本机已登录微信进程内存中的数据库密钥来解密 SQLCipher 数据库，仅用于读取用户自己的聊天数据。

## 安全说明

- 只读取本机微信数据库，不上传任何数据
- 不修改微信原始数据库和原始附件
- wechatauto/ 涉及读取微信进程内存获取数据库密钥及 SQLCipher 解密机制，项目尚未完成相关法律、平台规则及分发合规性审查，目前仅作为本地个人工具维护，不适合公开分发完整软件

## 许可证

本项目自研代码采用 **MIT License**（见根目录 `LICENSE`）。

第三方依赖 [wechatauto-replica](https://pypi.org/project/wechatauto-replica/) v1.2.9（作者：fanyuantaier）采用 **Apache-2.0**，许可证文件位于 `wechatauto/LICENSE`。

## 免责声明

本工具仅用于个人备份和学习研究。使用者需自行遵守微信软件许可协议及当地法律法规。

