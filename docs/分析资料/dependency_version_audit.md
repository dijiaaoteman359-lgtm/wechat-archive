# 依赖版本核实报告

> 日期：2026-11-08
> 只读检查

## 当前环境已安装版本

| 包名 | 版本 | 来源 |
|------|------|------|
| cryptography | 50.0.2 | 当前沙盒 Python 3.13.16 |
| colorama | 0.4.6 | 当前沙盒 Python 3.13.16 |

## wechatauto-replica v1.2.9 官方依赖声明

来源：PyPI JSON API（pypi.org/pypi/wechatauto-replica/1.2.9）

requires_dist 中与本项目相关的：
- `colorama>=0.4.6`
- `cryptography>=41.0.0`
- `zstandard>=0.19.0`

requires_python: `>=3.9`

## 对比

| 包名 | PyPI 声明 | 当前安装 | 是否满足 |
|------|----------|---------|---------|
| colorama | >=0.4.6 | 0.4.6 | ✅ 刚好满足 |
| cryptography | >=41.0.0 | 50.0.2 | ✅ 满足 |
| zstandard | >=0.19.0 | 0.25.0 | ✅ 满足 |

## Python 3.13 兼容性

- cryptography 50.0.2：已在 Python 3.13.16 中实际运行 ✅
- colorama 0.4.6：纯 Python，无编译扩展，兼容 ✅

## 其他依赖（wechatauto-replica 声明但本项目未使用）

wechatauto-replica 还声明了 uiautomation、pywin32、pyperclip、Pillow、psutil、winsdk、imageio-ffmpeg、pyautogui、opencv-python 等。

这些是 wechatauto-replica GUI 自动化功能的依赖，**本项目只使用 WeChatDB 数据读取功能，不需要这些 GUI 依赖**。

## 结论

1. cryptography 和 colorama 是 wechatauto-replica v1.2.9 官方声明的依赖
2. 当前安装的版本（cryptography 50.0.2、colorama 0.4.6）均满足要求
3. 版本固定需在干净 venv 中实测确认后再决定，本次不擅自选择
4. 不应将 wechatauto-replica 的全部 GUI 依赖加入 requirements.txt，只需加入数据读取所需的子集
