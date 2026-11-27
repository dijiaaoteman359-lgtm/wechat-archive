# 依赖安装复验报告

> 日期：2026-11-08
> 测试目录：C:\Temp\retest_1750868365

## 环境

- Python：3.13.16
- pip：26.1.2
- venv 路径：C:\Temp\retest_1750868365\.venv
- python 和 pip 同属一个 venv ✅

## 安装

`python -m pip install -r requirements.txt` 成功安装：
- xlsxwriter 3.3.0
- zstandard 0.25.0
- cryptography 50.0.2
- colorama 0.4.6
- 附带依赖：cffi 2.1.1、pycparser 3.12

**未通过 安装依赖.bat 脚本测试**（bat 末尾 pause 在非交互终端挂起）。实际使用 `python -m pip install -r requirements.txt` 直接安装。

## 版本验证

| 依赖 | 预期 | 实际 | 结果 |
|------|------|------|------|
| xlsxwriter | 3.3.0 | 3.3.0 | ✅ |
| zstandard | 0.25.0 | 0.25.0 | ✅ |
| cryptography | 50.0.2 | 50.0.2 | ✅ |
| colorama | 0.4.6 | 0.4.6 | ✅ |

## 程序启动

`python export.py --help` 正常输出帮助信息 ✅

## 回归测试

| 测试文件 | 结果 |
|---------|------|
| _test_search.py | 17/17 ✅ |
| _test_xlsx.py | ❌ ModuleNotFoundError: openpyxl |
| _test_file_archive.py | 15/15 ✅ |
| _test_media.py | 全部通过 ✅ |
| _test_html.py | 17/17 ✅ |
| _test_text_csv_json.py | 18/18 ✅ |

## 发现的问题

**openpyxl 缺失：** _test_xlsx.py 使用 openpyxl 读回验证 XLSX 文件，但 openpyxl 不在 requirements.txt 中。这是测试专用依赖，不是运行时依赖。当前开发环境已安装 openpyxl，所以之前测试通过，但全新 venv 中缺失。

## 验收结论

| 层级 | 结果 |
|------|------|
| 依赖安装（4个运行时依赖） | ✅ 通过 |
| 程序启动 --help | ✅ 通过 |
| 自动化测试 | ⚠️ 5/6 通过，_test_xlsx.py 缺测试依赖 openpyxl |

**requirements.txt 本身正确。** openpyxl 是测试专用依赖，应单独处理（如 requirements-dev.txt），不应加入运行时 requirements.txt。
