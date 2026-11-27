# 线程生命周期修复报告

> 日期：2026-11-09

## 新关闭流程

1. 用户点关闭 → closeEvent 调 request_close()
2. Worker 空闲 → 返回 True，窗口正常关闭
3. Worker 运行中 → 返回 False，event.ignore()，发 cancel()，设置 _pending_close
4. Worker 线程退出 → QThread.finished 信号 → deleteLater + 置 None
5. 若有 _pending_close → 再次 window.close()
6. 第二次关闭时 Worker 已 None → 正常关闭

## Worker 释放时机

- 结果信号（finished_ok/failed/cancelled）只更新 UI，不清理 Worker
- QThread.finished 信号才 deleteLater + 置 None
- 不在线程运行时 deleteLater

## 修改文件

- gui/pages/export_page.py：新关闭流程，_on_thread_finished
- gui/main_window.py：closeEvent 用 event.ignore()
- gui/workers/export_worker.py：sleep 分段检查取消
- _test_gui_export.py：重写测试

## 测试结果（16/16 通过）

| 测试 | 结果 |
|------|------|
| 页面创建 | ✅ |
| 会话列表 | ✅ |
| 搜索过滤 | ✅ |
| 勾选 | ✅ |
| 格式 | ✅ |
| 任务完成 | ✅ |
| 空闲关闭 | ✅ |
| 运行中首次关闭被忽略 | ✅ |
| 线程结束后 worker 清理 | ✅ |
| 日期校验 | ✅ |
| 目录检查 | ✅ |
| 连续两个任务 | ✅ |
| 取消后重启 | ✅ |

## 未测试

- 失败后重启（Worker 不会主动失败）
- 5 秒超时场景（协作取消下 0.3s 内退出）
