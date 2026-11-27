# 测试目录

本目录保存桌面版与数据层的独立验收脚本。脚本均为可单独运行的无框架测试，不依赖 pytest。

## 运行

在工程根目录执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\tests\run_all.ps1
```

首次运行前，在工程根目录创建独立测试环境：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-gui.txt -r requirements-dev.txt
```

或单独运行某个脚本：

```powershell
.\.venv\Scripts\python.exe .\tests\_test_search.py
```

测试脚本会自动把工程根目录加入 `sys.path`，因此无论从工程根目录还是 `tests/` 目录启动，都能导入根目录下的 `gui`、`exporters`、`export` 与 `search`；`wechatauto` 由 `requirements.txt` 从 PyPI 安装，不在公开仓库中。

## 约定

- `_test_xlsx.py` 的生成物输出到 `tests/_test_xlsx/`，该目录已被 `.gitignore` 忽略。
- 测试日志写入 `tests/logs/`，同样不进入版本库。
- 需要 Qt 的 GUI 测试优先使用 offscreen 平台；若本机缺少 Qt 运行库，请先在工程根目录执行 `安装依赖` 或参考 `docs/使用说明.txt`。
