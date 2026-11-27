# 第二阶段修复报告

> 日期：2026-11-09

## 修改文件

| 文件 | 修改内容 |
|------|---------|
| gui/pages/export_page.py | 增加日期校验、输出目录检查、shutdown()、Worker 清理 |
| gui/main_window.py | closeEvent 调用 export.shutdown() |
| _test_gui_export.py | 新增 4 项测试 |

## 线程关闭机制

- MainWindow.closeEvent 调用 ExportPage.shutdown()
- shutdown() 检测 Worker 是否运行，运行则 cancel() + wait(5000)
- 不使用 terminate()
- 任务结束后调用 _cleanup_worker()：deleteLater() + 置 None

## 测试结果（12/12 通过）

| 测试 | 结果 |
|------|------|
| 页面创建 | ✅ |
| 6个虚构会话 | ✅ |
| 搜索过滤 | ✅ |
| 多选 | ✅ |
| 格式选择 | ✅ |
| 任务启动 | ✅ |
| 任务完成 | ✅ |
| 取消任务 | ✅ |
| 开始晚于结束被阻止 | ✅ |
| 日期相同允许 | ✅ |
| 目录不存在被阻止 | ✅ |
| 空闲 shutdown | ✅ |

## 未测试

- Worker 运行期间关闭窗口（需要模拟 closeEvent）
- 输出路径不可写
- 连续启动两个任务
