# v1.1 最终发布审查

> 时间：2026-11-08

## 一、临时调试脚本

| 文件 | 用途 | 含真实信息 | 建议 |
|------|------|-----------|------|
| `_check_pi.py` | 调试 packed_info 结构 | 含真实 wxid 和路径 | **排除公开仓库**（加入 .gitignore） |
| `_test_file_archive.py` | 文件归档测试 | 虚构数据，无敏感 | 可保留 |
| `_test_media.py` | 视频归档测试 | 虚构数据 | 可保留 |
| `_test_search.py` | 搜索测试 | 虚构数据 | 可保留 |
| `_test_xlsx.py` | XLSX 测试 | 虚构数据 | 可保留 |

## 二、wechatauto/ 目录审查

### 来源
第三方项目 wechatauto-replica（v1.2.9），非本项目原创。

### 敏感机制
`wechatauto/db.py` 包含：
- 微信进程内存读取（ReadProcessMemory）
- SQLCipher 密钥派生
- 数据库解密

**这是本项目运行的核心依赖**——没有它就读不到聊天记录。

### 许可证
wechatauto/ 目录下**没有 LICENSE 文件**。公开前需确认原项目许可证（推测 MIT，但需核实）。

### 安全边界
- 该模块只读取本机已登录微信的数据
- 不绕过微信加密，不提取他人数据
- 但"内存扫描提取密钥"在部分地区可能存在法律争议

## 三、隐私脱敏复核

已确认清除：
- ✅ wxid_4qz0qkqro2tu22_5fbe → wxid_example_xxx
- ✅ 22774432398@chatroom → example@chatroom
- ✅ 纸鱼 → 测试用户
- ✅ D:\微信\聊天记录 → D:\微信数据
- ✅ D:\聊天记录导出助手\重制版 → D:\项目目录

残留风险：
- `_check_pi.py` 仍含真实路径（建议排除）
- `导出结果/` 含真实聊天记录（已在 .gitignore）

## 四、发布文件清单

### A. 可以公开
- README.md、CHANGELOG.md、requirements.txt、.gitignore
- export.py、search.py
- exporters/（media_archiver.py、xlsx_exporter.py）
- analysis/（脱敏后）
- _test_*.py（虚构数据测试）

### B. 必须排除
- `导出结果/`（真实聊天记录）
- `_check_pi.py`（调试脚本含真实路径）
- `__pycache__/`
- `*.bak` 备份
- 任何 `.db` 文件

### C. 需人工确认
- `wechatauto/`：是否包含原项目 LICENSE？是否允许公开？
- `wechatauto/db.py` 的内存扫描机制：公开前需确认法律合规性
- `export.py.bak`：备份文件，建议排除

## 五、.gitignore 检查

当前 .gitignore 已覆盖：导出结果、__pycache__、*.pyc、测试临时目录、*.db、*.bak、.env。

**建议补充：** `_check_pi.py`（调试脚本）
