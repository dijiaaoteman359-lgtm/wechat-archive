# 文档封版整理报告

> 日期：2026-11-08

## 修改文件

### README.md
1. 环境要求：Python 3.10+ 改为"Python 3.13.16 已验证，更低版本未经完整验证"
2. 安装：区分普通用户（requirements.txt）和开发测试（requirements-dev.txt）
3. 依赖列表：补充 cryptography、colorama，固定版本号
4. 目录结构：补充 requirements-dev.txt、安装依赖.bat、一键导出.bat
5. 安全说明：如实说明 wechatauto 涉及进程内存读取和解密，尚未完成合规审查，不适合公开分发

### CHANGELOG.md
1. 新增"依赖管理与验收"小节，记录：
   - 4 个运行时依赖固定版本
   - requirements-dev.txt 和 openpyxl
   - bat 脚本改进
   - 全新 venv 安装验证
   - 六组测试通过情况
2. 修复项补充 search.py 非字符串 content 异常隔离
3. 新增"未验证项"小节，如实列出未完成的验收

## 依据

- 全新 venv 实际下载安装 4 个依赖成功
- 六组测试实际运行通过
- 安装依赖.bat 在 venv 中实际运行成功

## 仍未验证

- 干净 Windows 系统（非 venv）安装
- Python/pip 缺失、安装失败等异常分支
- 低于 3.13 的 Python 版本
- 公开分发合规性
