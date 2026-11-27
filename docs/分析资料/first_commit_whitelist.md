# 首次 Git 提交白名单

> 时间：2026-11-08

## A. 可以纳入首次提交

| 文件 | 说明 |
|------|------|
| export.py | 主程序 |
| search.py | 搜索模块 |
| exporters/__init__.py | |
| exporters/media_archiver.py | 视频+文件归档 |
| exporters/xlsx_exporter.py | XLSX 导出 |
| requirements.txt | |
| README.md | 已脱敏，许可证表述正确 |
| CHANGELOG.md | 无敏感内容 |
| LICENSE | MIT，版权人已填 |
| NOTICE.txt | 已更正 Apache-2.0 |
| .gitignore | 已补全 |
| 使用说明.txt | 已脱敏（wxid_xxxx 为示例） |
| 安装依赖.bat | 仅 pip install |
| 一键导出.bat | 仅 python export.py |
| _test_file_archive.py | 虚构数据 |
| _test_media.py | 虚构数据 |
| _test_search.py | 虚构数据（wxid_a 为假） |
| _test_xlsx.py | 虚构数据（wxid_alice 为假） |

**analysis/ 可安全纳入：**
- search_acceptance.md、search_performance_research.md、search_feature_research.md
- privacy_sanitization_report.md、final_release_audit.md、final_precommit_check.md
- remaining_precommit_check.md、documentation_correction_report.md
- mit_license_completion.md、project_license_readiness.md
- third_party_license_audit.md、third_party_license_completion.md
- release_check.md

## B. 必须排除

| 文件/目录 | 原因 |
|-----------|------|
| 导出结果/ | 真实聊天记录 |
| wechatauto_logs/ | 运行日志 |
| _test_xlsx/ | 测试输出 |
| 搜索结果_*.html | 真实搜索结果 |
| _check_pi.py | 含真实路径（已在 .gitignore） |
| export.py.bak | 备份（已在 .gitignore） |
| analysis/reference/ | 第三方参考资料（已在 .gitignore） |

## C. 需要人工确认

| 文件 | 问题 |
|------|------|
| analysis/file_message_samples.md | 已脱敏，但含真实文件样本分析 |
| analysis/video_mapping_research.md | 已脱敏，但含逆向技术细节 |
| analysis/file_archive_acceptance.md | 已脱敏 |
| analysis/video_archive_acceptance.md | 已脱敏 |
| analysis/database_analysis.md | 含数据库结构分析 |
| analysis/development_plan.md | 已脱敏 |
| analysis/feature_gap.md | 已脱敏 |
| analysis/architecture.md、module_analysis.md、export_analysis.md | 未检查隐私 |
| analysis/technical_risks.md、media_archiving.md | 未检查隐私 |
| analysis/project_audit.md | 未检查隐私 |

## D. 暂缓纳入

| 目录 | 原因 |
|------|------|
| wechatauto/ | 含进程内存读取和密钥提取机制，Apache-2.0 解决代码许可证但不解决法律合规性。本地私有仓库可后续加入，首次提交先排除。 |
