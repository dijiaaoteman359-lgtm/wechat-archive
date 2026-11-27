# 第八阶段：GUI 后端接入前置审计

## 一、现有模块结构

| 模块 | 入口 | 依赖 |
|------|------|------|
| export.py | CLI argparse 主流程 | wechatauto.db.WeChatDB, exporters/xlsx_exporter, exporters/media_archiver |
| search.py | `search_in_chat(db, user, keyword, ...)` 函数 | 接收已打开的 db 对象 |
| gui/workers/export_worker.py | `ExportWorker(QThread)` | 纯演示，sleep 模拟 |
| gui/workers/search_worker.py | `SearchWorker(QThread)` | 纯演示 |
| gui/config.py | `get_output_dir()` / `set_output_dir()` | QSettings |

## 二、导出模块能否直接接入

**不能直接调用。** export.py 是 CLI 脚本，`main()` 用 argparse 解析参数，内部直接 `WeChatDB()` 打开数据库并遍历。GUI Worker 需要的是：
- 输入：会话名列表、格式列表、输出目录、日期范围
- 输出：逐会话进度信号、日志信号、完成统计

**适配方案：** 在 `ExportWorker.run()` 中，把当前 `time.sleep(0.1)` 循环替换为调用 export.py 中已有的核心函数（如 `export_one_chat()`），而非调用 `main()`。需要把 export.py 的导出逻辑拆成可复用函数（当前大部分逻辑在 main() 内）。

## 三、搜索模块能否直接接入

**可以函数级接入。** `search.py` 的 `search_in_chat(db, user, keyword, ...)` 已经是纯函数，接收 db 对象。但 GUI 需要先打开 WeChatDB 实例。

## 四、可直接复用 vs 需要适配

- **可直接复用：** `search_in_chat()`、`sanitize()`、`fmt_time()`、`xlsx_exporter.export_xlsx()`、`MediaArchiver`
- **需要适配：** export.py 主流程（在 main() 内）、会话列表获取（CLI 用 `-l` 列会话）
- **暂时无法接入：** 任何涉及 wechatauto/db.py 的密钥提取、数据库解密逻辑（红线，不修改）

## 五、Worker 现状

当前 ExportWorker/SearchWorker 是纯演示，信号设计已就绪（progress/log/finished_ok/failed/cancelled）。接入真实任务时：
- 取消机制已有 `threading.Event`，真实业务需在循环中分段检查
- 异常捕获已有 try/except
- 线程清理已有 `_on_thread_finished` + `deleteLater`

## 六、推荐接入顺序

1. 先接文件管理页（读取输出目录已有归档文件，不涉及数据库）
2. 再接搜索页（search.py 函数级复用，db 打开封装在 Worker 内）
3. 最后接导出页（需要拆分 export.py main() 逻辑）

## 七、风险

- WeChatDB 打开失败（微信未登录、权限）→ Worker.failed 信号
- 大数据量导出阻塞 → 分段 sleep 检查 cancel
- 不要在 GUI 线程打开 db，必须在 Worker.run() 内

## 八、必须保持不变的文件

wechatauto/db.py、gui/workers 的信号签名、gui/config.py、main_window.py closeEvent、测试文件。
