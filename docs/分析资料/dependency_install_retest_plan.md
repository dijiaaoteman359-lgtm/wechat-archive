# 依赖安装复验方案

> 日期：2026-11-08

## 前置

requirements.txt 已更新为 4 个固定版本依赖。

## 复验步骤

### 1. 全新虚拟环境
```
python -m venv .venv_retest
.\.venv_retest\Scripts\activate
```

### 2. 安装依赖
```
python -m pip install -r requirements.txt
```
预期：4 个包全部安装成功，退出码 0

### 3. 验证版本
```
python -m pip show xlsxwriter zstandard cryptography colorama
```
预期版本：
- xlsxwriter 3.3.0
- zstandard 0.25.0
- cryptography 50.0.2
- colorama 0.4.6

### 4. 程序启动
```
python export.py --help
```
预期：正常输出帮助信息，不连接微信数据库

### 5. 回归测试
依次运行 6 个测试文件：
- _test_search.py
- _test_xlsx.py
- _test_file_archive.py
- _test_media.py
- _test_html.py
- _test_text_csv_json.py

## 结果判定（三层分离）

| 层级 | 通过条件 |
|------|---------|
| 依赖安装 | pip install 退出码 0，4 个版本正确 |
| 程序启动 | --help 正常输出 |
| 自动化测试 | 6 个测试文件全部通过 |

## 注意

- 本方案尚未执行，实际结果待复验后填写
- 不连接真实微信数据库
