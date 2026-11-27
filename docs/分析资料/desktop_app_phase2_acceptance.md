# 桌面应用第二阶段验收报告

> 日期：2026-11-09
> PySide6 6.12.0 / Python 3.13.16 / Windows 11

## 新增文件

| 文件 | 职责 |
|------|------|
| gui/workers/__init__.py | workers 包 |
| gui/workers/export_worker.py | QThread 导出 Worker（演示，虚构数据） |
| gui/pages/export_page.py | 聊天导出页面 |
| requirements-gui.txt | PySide6==6.12.0 |
| _test_gui_export.py | 8 项 GUI 测试 |

## 修改文件

- gui/main_window.py：导出占位页替换为 ExportPage

## 页面功能

- 会话列表（6 条虚构数据，复选框多选）
- 会话搜索过滤
- 5 种格式复选框（HTML/TXT/CSV/JSON/XLSX）
- 时间范围选择（QDateEdit）
- 输出目录选择（浏览按钮）
- 开始/取消按钮
- 进度条 + 日志输出 + 结果统计

## Worker 设计

- QThread 后台运行，不阻塞主线程
- 信号：progress(current,total,name)、log(str)、finished_ok(dict)、failed(str)、cancelled()
- 协作式取消：检查 self._cancel 标志
- 不直接操作 GUI 控件

## 测试结果（8/8 通过）

| 测试 | 结果 |
|------|------|
| 页面创建 | ✅ |
| 6个虚构会话显示 | ✅ |
| 搜索过滤 | ✅ |
| 多选会话 | ✅ |
| 格式选择 | ✅ |
| 任务启动 | ✅ |
| 任务完成（进度/统计） | ✅ |
| 取消任务 | ✅ |

## 未完成

- 接入真实 WeChatDB（本阶段禁止）
- 真实导出文件生成
- 搜索页、文件管理页
- 关于页内容
- PyInstaller 打包

## 边界确认

- 未修改 export.py、search.py、exporters/、wechatauto/
- 未连接真实微信数据库
- 未读取真实聊天记录
