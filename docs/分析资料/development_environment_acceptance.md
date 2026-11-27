# 开发环境依赖安装与回归验收报告

> 日期：2026-11-08
> 测试目录：C:\Temp\dev_accept

## 环境

- Windows 11 家庭版（build 26200）
- Python：3.13.16
- venv 路径：C:\Temp\dev_accept\.venv
- pip：26.1.2
- 全新 venv，无继承依赖

## 依赖安装

`python -m pip install -r requirements-dev.txt` 成功。

| 包 | 版本 | 预期 | 结果 |
|---|------|------|------|
| xlsxwriter | 3.3.0 | 3.3.0 | ✅ |
| zstandard | 0.25.0 | 0.25.0 | ✅ |
| cryptography | 50.0.2 | 50.0.2 | ✅ |
| colorama | 0.4.6 | 0.4.6 | ✅ |
| openpyxl | 3.1.5 | 3.1.5 | ✅ |

## 回归测试

| 测试文件 | 通过 | 失败 |
|---------|------|------|
| _test_search.py | 17 | 0 |
| _test_xlsx.py | 全部通过 | 0 |
| _test_file_archive.py | 15 | 0 |
| _test_media.py | 全部通过 | 0 |
| _test_html.py | 17 | 0 |
| _test_text_csv_json.py | 18 | 0 |

## 结论

**全新 venv 中 5 个依赖安装正确，6 组测试全部通过。无警告，无异常。**
