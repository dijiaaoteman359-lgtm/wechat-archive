# 第二阶段代码质量审查

> 日期：2026-11-09

## 已确认问题

| # | 问题 | 位置 | 严重度 |
|---|------|------|--------|
| 1 | 关闭主窗口时不等待 Worker，可能 "QThread: Destroyed while thread is still running" | export_page.py 无 closeEvent | 高 |
| 2 | 开始日期晚于结束日期不校验 | export_page._start() | 中 |
| 3 | 输出目录不存在/不可写不检查 | export_page._start() | 中 |
| 4 | 取消后旧 Worker 对象不清理（Python GC 会回收，但显式 deleteLater 更安全） | export_page._on_cancelled | 低 |

## 潜在风险

- Worker 无 parent，页面关闭时 Worker 仍可能运行
- _start() 中 start_btn 已禁用，防止重复启动 ✅
- 取消后可重新启动（_cancel 只设标志，新 Worker 是新对象）✅
- 信号都在主线程处理（Qt::QueuedConnection 默认），不直接操作 GUI ✅
- cancelled 信号后 return，不会同时发 finished_ok ✅

## 已有测试覆盖

- 页面创建、会话列表、搜索过滤、多选、格式选择
- 任务启动、完成、取消
- 按钮状态恢复

## 未测试

- 关闭窗口时 Worker 清理
- 开始日期晚于结束日期
- 输出目录不存在
- 任务失败（failed 信号）
- 连续启动两个任务

## 必须修复

1. export_page 添加 closeEvent，关闭时取消并等待 Worker
2. _start() 校验开始日期 <= 结束日期

## 可以暂缓

- 输出目录可写检查（接入真实导出时再加）
- Worker deleteLater（GC 处理）

## 结论

**基本适合进入第三阶段，但建议先修复问题 1（窗口关闭线程清理）。**
