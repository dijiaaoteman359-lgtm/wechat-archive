# 依赖与安装流程审查

> 时间：2026-11-08

## 第三方依赖核对

实际 import 的第三方包：
- `xlsxwriter` — xlsx_exporter.py
- `zstandard` — wechatauto/db.py（间接，requirements 已列）

**requirements.txt 覆盖完整。**

## 已确认正常

- requirements.txt 两个依赖均正确
- 安装依赖.bat 使用 `python -m pip install`，正确
- 一键导出.bat 使用 `cd /d %~dp0`，正确处理中文路径
- 使用说明.txt 参数与 export.py 一致

## 已确认问题

| 问题 | 位置 | 说明 |
|------|------|------|
| 未检查 Python 是否安装 | 安装依赖.bat | 如果系统没有 Python，直接报错，无友好提示 |
| pip 安装失败无提示 | 安装依赖.bat | echo 显示乱码（???????），中文编码问题 |
| 版本未固定 | requirements.txt | `>=` 可能导致未来装到不兼容版本 |

## 潜在风险

- Windows 中文路径下 `python` 命令是否在 PATH 中未验证
- 首次运行需要微信登录，使用说明已提及但不够醒目

## 建议修复

1. requirements.txt 固定为 `xlsxwriter==3.3.0`、`zstandard==0.25.0`（当前验证版本）
2. 安装依赖.bat 加 `python --version` 检查，失败时提示安装 Python
3. 修复 bat 中 echo 中文乱码

## 结论

**当前安装流程基本可用，但不具备干净 Windows 环境一键验收条件。** 主要缺 Python 环境检查和友好错误提示。
