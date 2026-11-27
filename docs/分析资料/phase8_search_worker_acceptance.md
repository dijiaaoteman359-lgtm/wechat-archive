# 第八阶段第二步 B：SearchWorker 接入搜索服务（FakeDB 阶段）验收报告

## 一、修改文件及原因
- `gui/workers/search_worker.py`：前序轮次将 Worker 改为可接收注入 db 对象、真实路径委托 `search_all_chats()`，保留演示兼容路径；本轮（测试安全性最终修订）**未改动 Worker 源码**，主体逻辑维持冻结。
- `_test_gui_search_worker.py`：独立测试文件，定义 FakeDB / RawNameDB / BlockingDB，使用真实 `QThread.start()` 启动并连接 Qt 信号校验；不是 Worker 源码副本。本轮修复超时清理、阻塞取消异常清理、name 回退独立验证。
- 本报告：`analysis/phase8_search_worker_acceptance.md`。

未修改：search.py、wechatauto/db.py、gui/pages/search_page.py、gui/main_window.py、其他页面、CLI 模块、既有测试文件。

### 本轮（测试修订）修正的问题
1. **超时安全清理**：新增 `safe_cleanup(worker)`，仅在线程 `isRunning()` 为 False（未启动或已结束）时才 `deleteLater()`；若仍在运行，先再等一个超时，仍未结束则明确判失败且**不销毁线程**。所有测试分支统一走该清理，不因断言失败跳过。
2. **阻塞取消 try/finally**：第 12 项用例在 `finally` 中无条件 `release.set()` 解除数据库阻塞并等待 Worker 结束；只有确认结束才 `deleteLater()`。`entered.wait()` 超时直接判失败，不把 Worker 自行报错退出当作取消成功。
3. **name 回退独立验证**：新增 `RawNameDB` 原样返回四种会话字典，不在 DB 层提前回退；分别断言正常名称、`None`、空串、字段缺失四种情况由 `_resolve_chats()` 自身回退到 username。
4. **注释口径**：运行期间取消的注释改为“取消请求后完成当前会话，并保留该会话结果；停止处理后续会话”。

### 前序轮次已冻结的源码结论
1. **取消检查前置**：`_run_real()` 在 `_resolve_chats()`、`list_message_chats()`、`search_all_chats()` 等任何数据库访问之前先检查 `self._cancel.is_set()`；已置位则直接发 `cancelled()` 返回，不查数据源、不发 `result_ready`/`finished_ok`。取消优先于空关键词判断。
2. **取消后不报告完整进度**：先判断 `result["cancelled"]`，取消路径不发完整完成进度，仅回传已有结果、记取消日志、发 `cancelled()`；完整进度只在正常完成或部分失败路径发出。
3. **进度总数语义**：会话列表明确（`self.chats` 非 None）时总数已知，发 `progress(0, total)`，完成时发 `progress(total, total)`；`chats=None`（全部会话）总数由服务层发现、Worker 不额外查询列表，只发一次 `progress(0, 0)` 表示进度未知，完成后不再补发完成进度。
4. **会话名回退**：`_resolve_chats()` 回退表达式为 `c.get("name") or c["username"]`，name 缺失/None/空串均回退 username。

## 二、新旧调用链对比
- 改造前：`SearchWorker.run()` → 遍历演示常量 `ALL_MSGS`，内部完成会话/日期过滤、关键词匹配、结果组装。
- 改造后（注入 db）：`SearchWorker._run_real()` → 解析会话 → `search_all_chats(db, keyword, chats=..., start=..., end=..., msg_type=None, cancel_event=...)` → 服务层返回结果 → Worker 映射为信号。
- Worker 内不再实现分页、关键词匹配、时间排序、统计累计和跨会话遍历；这些逻辑仍由 search.py 负责。
- 未注入 db（`db=None`）时保留原演示路径 `_run_demo()`，供尚未接入后端的页面与既有测试使用。

## 三、依赖注入方式
- 构造函数新增可选末位参数 `db=None`：`__init__(self, keyword, chats, date_start=None, date_end=None, parent=None, db=None)`。
- db 为外部传入的就绪对象；Worker 不创建、不关闭、不管理数据库生命周期，本阶段 FakeDB 生命周期由测试代码控制。
- 既有页面调用 `SearchWorker(kw, chats, date_start=..., date_end=...)` 位置参数与默认值不受影响，构造兼容。

## 四、Qt 信号映射关系（信号名与参数类型未变）
| 服务层状态 | Worker 信号 |
|-----------|-------------|
| 正常完成（含无匹配） | `result_ready(list)` → `finished_ok(dict{matched, scanned, elapsed})` |
| 部分读取失败 | 先 `result_ready(已取得结果)`，`log(部分失败提示)`，再 `finished_ok(dict 附加 partial=True、failed_chats)`；不走 `failed` |
| 用户取消 | 先 `result_ready(已取得结果，如有)`，再 `cancelled()`；**不再发** `finished_ok` |
| 空关键词（输入错误） | `failed("empty keyword")`，不查数据源 |
| 数据库/服务调用异常 | `failed(str(e))` |

信号清单保持不变：`progress(int,int)`、`log(str)`、`result_ready(list)`、`finished_ok(dict)`、`failed(str)`、`cancelled()`。

## 五、取消机制与线程清理
- 复用现有 `threading.Event`（`self._cancel`），同一 Event 传入 `search_all_chats(cancel_event=...)`。
- 取消仅会话粒度：当前会话返回后才停止后续会话；单会话执行期间无即时中断。
- 未使用 sleep 模拟取消、未强杀线程。测试侧统一由 `safe_cleanup()` 清理：`isRunning()` 为 False 才 `deleteLater()`；运行中则再等待一个超时，仍未结束即判失败且不销毁线程。
- 阻塞取消用例在 `finally` 中无条件置 `release`、等待 Worker 结束，再按上述规则清理，不依赖 BlockingDB 内部 3000ms 兜底超时。

## 六、FakeDB 测试覆盖（真实 QThread，信号实测）
FakeDB 仅实现 `get_messages(user, limit, offset)`、`list_message_chats()`，统计调用次数与会话维度记录。覆盖：
1. 正常搜索命中并使用注入 FakeDB；`chats=None` 进度未知，只发一次 `(0,0)`。
2. 无匹配，正常完成、matched=0，不发结果列表。
3. 空关键词报告输入错误，不调用数据源，无成功/取消信号。
4. 多会话合并与时间倒序。
5. 指定会话列表：总数已知，完成进度 `(1,1)`，未查询其他会话。
6. 三会话中只选一个：结果与数据源调用均不含其他会话。
7. name 四种情况独立回退验证（`RawNameDB` 原样返回，DB 层不提前回退）：正常名称匹配、`None` 回退 username、空串回退 username、字段缺失回退 username，并断言解析集合覆盖四种情况。
8. 单会话读取失败：保留成功结果、`partial=True`、`failed_chats` 记录、有日志，不算整体失败。
9. 数据库接口抛异常走 `failed`，无成功信号。
10. 会话之间取消：保留首会话结果、发 `cancelled`、不发 `finished_ok`、不发完整进度。
11. 开始前已取消：`list_message_chats`/`get_messages` 均未调用，无进度、无结果、发 `cancelled`。
12. 运行期间取消：阻塞式 FakeDB + 双 Event，`try/finally` 保证释放与等待；确认 Worker 进入数据库调用后再 cancel；断言线程结束、`cancelled` 恰好一次、无 `finished_ok`、无完整进度、当前会话结果保留、第二会话未被处理。
13. 连续两个 Worker 无资源冲突。
14. 委托 `search_all_chats`（spy 计数），结果来自服务层。

测试通过 `worker.start()` 真实启动 QThread（未直接调用 `run()`）；`run_worker()` 校验 `wait()` 返回值与 `isFinished()`，超时即判失败；所有分支经 `safe_cleanup()` 确认结束后再 `deleteLater()`；连接 `progress/result_ready/finished_ok/failed/cancelled/log` 信号记录实际发出情况。

### 三个关键问题如何验证
- **进度未知**：全部会话（`chats=None`）用例断言 `rec.progress == [(0,0)]`，完成后不补发完成进度；指定会话用例断言最后一条进度为 `(total,total)`。
- **运行期间取消**：`BlockingDB` 在指定会话 `get_messages` 内置 `entered` 并阻塞于 `release`；主线程先等 `entered` 确认 Worker 正在执行，再 `cancel()`；`finally` 中置 `release` 并等待结束，断言 `cancelled==1`、无 `finished_ok`、无完整进度、当前会话结果保留、第二会话未被查询。
- **指定会话筛选**：三会话 FakeDB 只传入一个显示名，断言结果集合仅含该会话，且 `per_user` 记录只出现被选中的 username。
- **name 回退**：`RawNameDB` 原样返回 `正常名称 / None / "" / 缺字段` 四行，分别断言解析后对应 username 的显示名；DB 层不做 `or username` 提前转换。

## 七、实际测试命令与结果
- `python -u _test_gui_search_worker.py`：**75 passed, 0 failed**。
- `python -u _test_gui_search.py`（搜索页既有回归）：**19 passed, 0 failed**。
- `python -u _test_gui_main.py`（主窗口既有回归）：**31 passed, 0 failed**。
- `python -u _test_search_service.py`（服务层回归）：**42 passed, 0 failed**。
- `python -u _test_search.py`（CLI 搜索回归）：**17 passed, 0 failed**。
- `python -m py_compile gui/workers/search_worker.py _test_gui_search_worker.py`：通过。

## 八、未解决问题及原因
- 真实数据库对象的创建入口、线程归属、线程安全、关闭方法、共享与释放策略仍为未知，本轮未接入真实 db；真实提供方需后续单独审查 db 公开接口后确定。
- 单会话 `search_in_chat()` 执行期间无即时取消能力（设计限制）。
- SearchPage 尚未注入 db，仍走演示兼容路径；页面改造属下一阶段。

## 九、禁止范围核查
本轮未修改 search.py、wechatauto/db.py、SearchPage、主窗口、其他页面与 CLI；未连接真实数据库、未创建真实 WeChatDB 实例；未改变现有 Qt 信号签名。
