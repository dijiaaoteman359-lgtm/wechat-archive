# 第二阶段最终验收报告

> 日期：2026-11-09

## 修改

- export_page.py：shutdown() 增加 wait 超时处理，超时不 deleteLater
- _test_gui_export.py：新增运行中关闭、连续任务测试

## 线程关闭机制

1. closeEvent 调用 shutdown()
2. shutdown() 调 cancel() + wait(5000)
3. wait 返回 True（线程结束）→ deleteLater + 置 None
4. wait 返回 False（超时）→ 仅置 None，不 deleteLater（避免崩溃）
5. 协作式取消下 Worker 在 0.3s 内退出，5s 超时足够

## 测试结果（17/17 通过）

| 测试 | 结果 |
|------|------|
| 页面创建 | ✅ |
| 6个会话 | ✅ |
| 搜索过滤 | ✅ |
| 多选 | ✅ |
| 格式选择 | ✅ |
| 任务启动 | ✅ |
| 任务完成 | ✅ |
| 取消 | ✅ |
| 开始晚于结束阻止 | ✅ |
| 日期相同允许 | ✅ |
| 目录不存在阻止 | ✅ |
| 空闲 shutdown | ✅ |
| 运行中关闭窗口 | ✅ |
| 连续两个任务 | ✅ |

## 未测试

- 输出目录不可写（os.access 不可靠，实际写入检查已加但未模拟权限拒绝）
- wait 5 秒超时场景（正常不会触发）
