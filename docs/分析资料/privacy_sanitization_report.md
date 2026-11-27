# 隐私脱敏报告

> 时间：2026-11-08

## 已处理

| 文件 | 脱敏内容 |
|------|---------|
| analysis/file_message_samples.md | wxid、群号、昵称、绝对路径 |
| analysis/file_archive_acceptance.md | wxid、群号、昵称、绝对路径 |
| analysis/video_mapping_research.md | wxid、群号、绝对路径 |
| analysis/database_analysis.md | wxid 示例、绝对路径 |
| analysis/development_plan.md | 绝对路径 |
| analysis/feature_gap.md | 绝对路径 |
| analysis/media_archiving.md | 绝对路径 |
| README.md | 绝对路径 |
| CHANGELOG.md | 无敏感内容（仅版本记录） |
| export.py | 绝对路径（默认输出目录） |
| search.py | 无敏感内容 |

脱敏替换：
- wxid_xxx → wxid_example_xxx
- 群号 → example@chatroom
- 真实昵称 → 测试用户
- D:\微信\聊天记录 → D:\微信数据
- D:\聊天记录导出助手\重制版 → D:\项目目录

## 未发现问题

- README.md、CHANGELOG.md：无真实隐私
- _test_*.py：使用虚构数据
- requirements.txt：无敏感内容

## 待人工确认

- `_check_pi.py`、`_dbg_v.py` 等临时调试脚本含真实路径，建议删除或加入 .gitignore
- `导出结果/` 目录含真实聊天记录，已在 .gitignore 中排除
- `wechatauto/` 目录可能含密钥提取逻辑，公开前需人工审查
