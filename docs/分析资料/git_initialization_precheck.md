# Git 初始化前只读检查

> 时间：2026-11-08

## 一、Git 环境

- **Git 未安装**：`git --version` 命令不存在。需先安装 Git for Windows。
- 项目目录无 `.git`，尚未初始化。

## 二、.gitignore 检查

已覆盖：导出结果/、__pycache__/、*.pyc、*.db、*.key、*.bak、_check_pi.py、.env、.vscode/、.idea/

**遗漏（建议补充）：**
- `wechatauto_logs/` — 运行日志
- `_test_xlsx/` — 测试输出 XLSX
- `搜索结果_*.html` — 搜索结果输出
- `analysis/reference/` — 第三方参考资料（Moect.zip）

## 三、候选文件清单

### A. 可纳入版本控制
- export.py、search.py、exporters/
- README.md、CHANGELOG.md、LICENSE、NOTICE.txt
- requirements.txt、使用说明.txt
- 安装依赖.bat、一键导出.bat
- _test_*.py（虚构数据测试）
- .gitignore

### B. 必须排除
- `导出结果/` — 含全部真实聊天记录 HTML/TXT/XLSX、真实姓名、真实群名、真实附件文件（pdf/docx/exe）
- `wechatauto_logs/` — 运行日志
- `_test_xlsx/` — 测试输出
- `搜索结果_吃饭.html` — 真实搜索结果
- `_check_pi.py` — 已在 .gitignore
- `export.py.bak` — 已在 .gitignore

### C. 需作者确认
- `wechatauto/` — Apache-2.0 代码，但含进程内存读取机制。本地私有仓库可保留，公开仓库需重新评估。
- `analysis/reference/Moect.zip` — 第三方参考代码，版权不明
- `analysis/*.md` — 部分含技术细节，已脱敏但仍建议审查后再决定是否公开

## 四、隐私风险

**严重：** `导出结果/` 目录包含完整真实聊天记录导出，含真实姓名（199 个会话名）、真实群聊、真实附件文件。必须确保 .gitignore 生效后再 init。

## 五、结论

**不具备立即初始化条件**，需先：
1. 安装 Git
2. 补充 .gitignore（wechatauto_logs/、_test_xlsx/、搜索结果_*.html、analysis/reference/）
3. 确认 wechatauto/ 是否纳入版本控制
4. 确认 analysis/reference/Moect.zip 处理方式
