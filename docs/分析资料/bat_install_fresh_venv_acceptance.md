# 安装依赖.bat 全新 venv 下载安装验收

> 日期：2026-11-08
> 测试目录：C:\Temp\bat_fresh

## 环境

- Python：3.13.16（venv）
- venv 路径：C:\Temp\bat_fresh\.venv
- 初始状态：4 个依赖均未安装（ModuleNotFoundError 确认）

## 执行命令

```
.venv\Scripts\activate.bat
安装依赖.bat
```

## 实际输出

```
=== Checking Python ===
=== Checking pip ===
=== Installing dependencies ===
Looking in indexes: https://mirrors.huaweicloud.com/repository/pypi/simple/
Collecting xlsxwriter==3.3.0
  Downloading xlsxwriter-3.3.0-py3-none-any.whl (179 kB)
Collecting zstandard==0.25.0
  Downloading zstandard-0.25.0-cp313-cp313-win_amd64.whl (506 kB)
Collecting cryptography==50.0.2
  Downloading cryptography-50.0.2-cp311-abi3-win_amd64.whl (3.8 MB)
Collecting colorama==0.4.6
  Downloading colorama-0.4.6-py2.py3-none-any.whl (25 kB)
Collecting cffi>=2.0.0
  Downloading cffi-2.1.1-cp313-cp313-win_amd64.whl (185 kB)
Collecting pycparser
  Downloading pycparser-3.12-py3-none-any.whl (62 kB)
Installing collected packages: zstandard, xlsxwriter, pycparser, colorama, cffi, cryptography
Successfully installed cffi-2.1.1 colorama-0.4.6 cryptography-50.0.2 pycparser-3.12 xlsxwriter-3.3.0 zstandard-0.25.0
=== Done. Dependencies installed. ===
```

## 验收结果

| 检查项 | 结果 |
|-------|------|
| venv 中无依赖 | ✅ 确认 |
| bat 使用 venv Python | ✅（激活后 python 指向 venv） |
| 4 个依赖实际下载 | ✅ 全部 Downloading |
| xlsxwriter 3.3.0 | ✅ |
| zstandard 0.25.0 | ✅ |
| cryptography 50.0.2 | ✅ |
| colorama 0.4.6 | ✅ |
| 成功提示 | ✅ |
| 退出码 | 0 |
| export.py --help | ✅ 正常输出 |

## 结论

**安装依赖.bat 在全新 venv 中完整下载安装 4 个运行时依赖成功，程序 --help 正常启动。**
