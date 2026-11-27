# 开发依赖说明

> 日期：2026-11-08

## 运行时 vs 开发测试依赖

- **requirements.txt**：用户运行导出工具所需的依赖（4个）
- **requirements-dev.txt**：开发和运行测试额外需要的依赖（+1个）

## openpyxl

- 版本：3.1.5（当前开发环境已通过测试的版本）
- 用途：_test_xlsx.py 中用 `openpyxl.load_workbook` 读回生成的 XLSX 文件，验证 sheet 数量、单元格内容和公式安全
- 不是运行时依赖：导出本身用 xlsxwriter 写入，不需要 openpyxl

## 其他测试依赖核查

| 模块 | 用途 | 是否在 requirements.txt |
|------|------|----------------------|
| zstandard | 测试中模拟 zstd 压缩数据 | ✅ 运行时依赖 |
| tracemalloc | 标准库，内存测试 | 标准库，无需声明 |
| 其余 | 标准库或项目内部模块 | - |

除 openpyxl 外，无其他缺失的第三方测试依赖。

## requirements-dev.txt 内容

```
-r requirements.txt
openpyxl==3.1.5
```

## 新环境安装测试依赖

```
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install -r requirements-dev.txt
python _test_search.py
python _test_xlsx.py
python _test_file_archive.py
python _test_media.py
python _test_html.py
python _test_text_csv_json.py
```
