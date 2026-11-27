# 封版前项目审计报告

> 日期：2026-11-08

## 一、项目目录

### 根目录文件

| 文件 | 状态 |
|------|------|
| export.py | ✅ 主程序 |
| search.py | ✅ 搜索模块 |
| exporters/ | ✅ 含 media_archiver.py、xlsx_exporter.py |
| requirements.txt | ✅ 4 个运行时依赖 |
| requirements-dev.txt | ✅ 含 openpyxl |
| 安装依赖.bat | ✅ |
| 一键导出.bat | ✅ |
| README.md | ✅ |
| CHANGELOG.md | ✅ |
| LICENSE | ✅ MIT |
| NOTICE.txt | ✅ |
| 使用说明.txt | ✅ |
| .gitignore | ✅ |

### 六组测试文件
- _test_search.py ✅
- _test_xlsx.py ✅
- _test_file_archive.py ✅
- _test_media.py ✅
- _test_html.py ✅
- _test_text_csv_json.py ✅

### 发现的问题

| 文件 | 问题 | 建议 |
|------|------|------|
| export.py.bak | 备份文件 | .gitignore 已忽略 *.bak，无需处理 |
| _check_pi.py | 调试脚本 | .gitignore 已忽略 |
| 导出结果/ | 含真实聊天记录 | .gitignore 已忽略 |
| _test_xlsx/ | 测试输出 | .gitignore 已忽略 |
| wechatauto_logs/ | 运行日志 | .gitignore 已忽略 |
| analysis/ | 技术报告 | 部分纳入，reference/ 已忽略 |

## 二、Git 工作区

**注意：当前环境未安装 git 命令，无法执行 git status 等检查。**

已知信息（来自历史记录）：
- 分支：main
- 首次提交：f6282b8
- 标签：v1.1.0（不得移动）
- 本轮修改了 README.md、CHANGELOG.md、requirements.txt、requirements-dev.txt、安装依赖.bat
- 新增多个 analysis/ 报告

## 三、建议提交的文件

- README.md（更新）
- CHANGELOG.md（更新）
- requirements.txt（更新）
- requirements-dev.txt（新增）
- 安装依赖.bat（更新）
- analysis/ 下的报告文档（除 reference/）

## 四、不应提交的文件

- wechatauto/（第三方依赖，暂不纳入）
- 导出结果/（真实聊天记录）
- _test_xlsx/（测试输出）
- wechatauto_logs/
- *.bak、__pycache__/
- _check_pi.py
