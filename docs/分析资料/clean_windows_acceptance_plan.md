# 干净 Windows 环境验收方案（修订版）

> 版本：当前工作区（v1.1.0 之后）
> 日期：2026-11-08
> 修订：根据审查意见调整

## Python 版本结论

**本轮验收建议使用 Python 3.10+。**

说明：
- `from __future__ import annotations` 本身只要求 Python 3.7+，不能据此证明项目最低版本为 3.10。
- wechatauto-replica v1.2.9 在 PyPI 标注要求 Python 3.9+。
- xlsxwriter 3.3.0 和 zstandard 0.25.0 均支持 3.8+。
- 真正的最低兼容版本需要结合全部自研源码语法和实际运行验证，**当前标注为"待验证"**。
- 本轮验收使用 Python 3.10+，不以此作为最低版本结论。

## 验收环境要求

- Windows 10/11（干净虚拟机或独立环境）
- Python 3.10+（本轮建议版本）
- 微信 PC 版 4.x（仅验证启动时不崩溃，不读取数据库）
- 网络可访问 PyPI

## 验收范围

本轮只验收：
- Python 环境检查
- 依赖安装流程
- 命令行启动和帮助信息
- 路径兼容性

**不执行：** 真实聊天记录读取、数据库解密、实际导出。

启动验证方式：运行 `python export.py --help`，确认该命令不初始化微信数据库连接。

## Git 版本说明

- 验收对象：当前工作区文件
- v1.1.0 标签为此前创建，本次验收**不得移动或覆盖**
- 验收时需记录：当前 Git 分支、最新提交哈希、工作区是否有未提交修改
- 工作区的后续修改不属于 v1.1.0 标签内容

## 验收场景

### 场景 A：正常安装
1. 全新 Windows，安装 Python 3.10+，加入 PATH
2. 复制项目到非系统目录
3. 双击 `安装依赖.bat`
4. 预期：显示 "Done. Dependencies installed."，退出码 0
5. 运行 `python export.py --help`
6. 预期：显示帮助信息，不报错，不连接微信数据库

### 场景 B：Python 不在 PATH
1. Python 已安装但未加入 PATH
2. 双击 `安装依赖.bat`
3. 预期：显示 "[ERROR] Python not found"，退出码非 0
4. 说明：此场景验证的是 PATH 配置问题，不是系统没有 Python

### 场景 C：系统未安装 Python
1. 干净 Windows 虚拟机，不安装 Python
2. 双击 `安装依赖.bat`
3. 预期：显示 "[ERROR] Python not found"
4. 说明：与场景 B 结果相同，但测试目的是确认脚本对完全无 Python 环境的处理

### 场景 D：pip 不可用
1. 使用独立测试环境，确保该 Python 解释器无法执行 `python -m pip`
2. **不要误用普通开发环境**（开发环境已有 pip）
3. 双击 `安装依赖.bat`
4. 预期：显示 "[ERROR] pip not found"，退出码非 0

### 场景 E：依赖安装失败
1. 在正常 Python 环境中，模拟 pip 安装失败（如断开网络）
2. **不要修改 requirements.txt 来制造失败**
3. 双击 `安装依赖.bat`
4. 预期：显示 "[ERROR] Installation failed"，退出码非 0
5. **确认：** 不会错误显示 "Done" 成功提示

### 场景 F：中文路径
1. 项目放在中文路径（如 `D:\项目目录\`）
2. 执行安装依赖.bat
3. 执行 `python export.py --help`
4. 预期：脚本正确定位项目目录，无路径错误

### 场景 G：带空格路径
1. 项目放在带空格路径（如 `D:\My Project\`）
2. 执行安装依赖.bat
3. 执行 `python export.py --help`
4. 预期：脚本正确定位项目目录，无路径错误

## 验收通过标准

- 所有场景按预期输出
- `pip show xlsxwriter zstandard` 显示版本与 requirements.txt 一致
- `python export.py --help` 正常显示，不连接微信数据库
- 中文路径和空格路径下均无报错

## 当前环境无法模拟

- 真正干净的 Windows 虚拟机
- 系统完全未安装 Python
- pip 完全缺失的独立环境
- 网络完全断开
