# 第八阶段第二步 C：SearchPage 接入注入 db（FakeDB 阶段）验收报告

## 一、修改文件及原因
- `gui/pages/search_page.py`：为页面增加可选 db 注入入口，创建 Worker 时把 db 传入其构造函数；按注入会话列表填充会话下拉；补全进度未知、部分失败、整体异常、取消等状态的页面展示与控件恢复；未复制任何搜索/分页/匹配/排序/统计逻辑。本轮可靠性修订：新搜索通过前置检查后、创建 Worker 前清空 `self._results` 与 `self._last_stats`，避免残留上一次结果。
- `_test_gui_search_page_fake.py`（新增，本轮修订）：页面级独立测试，使用 FakeDB + 真实 `QApplication`、真实 `QThread.start()`，连接信号实测页面状态变化。本轮修复阻塞进入确认、进度信号连接时机、阻塞用例 `try/finally` 清理，并新增连续搜索结果清理回归。
- 本报告：`analysis/phase8_search_page_acceptance.md`。

未修改：`gui/workers/search_worker.py`、`search.py`、`wechatauto/db.py`、`gui/main_window.py`、其他 GUI 页面、CLI 模块、既有测试文件。未改主题、字体、颜色、布局与视觉风格。

### 本轮可靠性修订内容
1. **页面结果状态复位**：`_start()` 通过关键词、日期、生命周期检查之后、新建 Worker 之前，清空 `self._results = []`、`self._last_stats = {"matched": 0, "scanned": 0}`，与既有表格清空、进度重置、导出禁用一并执行；输入/日期/生命周期检查未通过时不破坏正在显示的有效状态。
2. **阻塞进入确认**：第 10、11、17 项先检查 `entered.wait(3.0)` 返回值；未在超时内进入 DB 阻塞位置即判失败，不把未发生的重复点击保护/取消/关闭场景算作通过。
3. **阻塞用例 finally 清理**：三项均用 `try/finally`，`finally` 中无条件 `release.set()` 解除阻塞，有超时等待 Worker 结束、处理 Qt 事件并校验页面引用已清理；未确认结束则判失败并输出运行状态，不 `deleteLater()`、不 `terminate()`。
4. **进度信号连接时机**：第 15 项在 Worker 启动前通过 ProbeWorker 子类挂接 `progress` 监听，消除信号早于连接的竞争；不靠 sleep 或降速掩盖。
5. **连续搜索结果清理回归**：新增用例验证第二次零命中后表格、`self._results`、导出按钮、统计命中数全部复位。
6. **阻塞超时单位修正**：`threading.Event.wait()` 单位为秒，第 10/11/17 项 `entered.wait()` 与 `BlockingDB.release.wait()` 由误写的 `3000`（秒）改为 `3.0`（秒）；`QThread.wait(3000)` 仍为毫秒，保持不变。

## 二、改造前后调用链对比
- 改造前：`SearchPage._start()` → `SearchWorker(kw, chats, ...)`（db=None）→ Worker 演示路径 `_run_demo()`，遍历演示常量。
- 改造后（注入 db）：`SearchPage._start()` → `SearchWorker(kw, chats, ..., db=self._db)` → `_run_real()` → `search_all_chats(db, keyword, chats=..., start=..., end=..., msg_type=None, cancel_event=...)` → FakeDB。
- 未注入 db（db=None）时保留原演示路径，既有页面与旧调用方式不受影响。

## 三、依赖注入方式
- 构造函数新增可选末位参数：`SearchPage(parent=None, db=None)`。主窗口现有 `SearchPage()` 调用位置参数与默认值保持兼容。
- db 为外部传入的就绪对象；页面不创建、不关闭、不管理数据库生命周期，也不把外部注入的 db 在关闭时释放。本阶段 FakeDB 由测试代码创建与管理。
- 会话下拉在注入 db 时通过 `db.list_message_chats()` 填充显示名；读取会话列表失败时下拉仅保留“全部会话”，不阻塞页面构造，错误在后续 Worker 搜索路径上报出。

## 四、输入与信号映射
**输入传递**：关键词（`kw_edit`）、会话范围（`chat_combo`，`None` 表示全部）、起始/结束日期（`start_date`/`end_date`，`yyyy-MM-dd`）。

| 服务/Worker 状态 | 页面处理 |
|------------------|----------|
| 正常完成（含无匹配） | `result_ready` 刷新结果表；`finished_ok` 显示命中/扫描数量，恢复搜索按钮、禁用取消按钮，有结果时启用导出 |
| 部分读取失败 | 保留已取得结果；`finished_ok` 携带 `partial=True`、`failed_chats`，标签追加“部分会话读取失败”及失败会话标识 |
| 整体失败/异常 | `failed(str)` 显示错误信息，重置进度条，恢复搜索按钮、禁用取消按钮 |
| 用户取消 | `cancelled()` 显示“已取消”，保留 Worker 已返回结果，恢复控件，不误报成功 |
| 进度未知 `(0,0)` | 进度条进入不确定态（`setRange(0,0)`），不显示 0%、不做除零 |
| 进度已知 | 按 `(cur,total)` 设置范围与值，`cur` 钳制在 `total` 内 |

信号名称与参数类型沿用已冻结的 Worker 定义：`progress(int,int)`、`log(str)`、`result_ready(list)`、`finished_ok(dict)`、`failed(str)`、`cancelled()`；页面另连接 `finished` 做线程结束清理。

## 五、Worker 生命周期与页面关闭处理
- **单活动 Worker**：`_start()` 在启动前检查 `_cleanup_pending` 与 `worker.isRunning()`；上一次未结束时拒绝再次启动，不会产生第二个并发 Worker。
- **取消**：`_cancel()` 仅调用 `worker.cancel()`（置 `threading.Event`），不使用 `terminate()` 强杀线程。
- **结束清理**：Worker `finished` 信号触发 `_on_thread_finished()`，确认后 `deleteLater()` 并清空 `self._worker`、解除清理挂起标记；引用清理在页面侧完成。
- **页面关闭**：`request_close()` 复用既有主窗口关闭机制——若 Worker 正在运行，置 `_pending_close`、调用 `cancel()` 并返回 `False`，主窗口 `closeEvent` 拦截关闭；待线程 `finished` 后在 `_on_thread_finished()` 中再触发窗口关闭。未在 QThread 运行时销毁 Worker。
- 页面不管理注入 db 的生命周期；关闭时不关闭外部 FakeDB。

## 六、FakeDB 测试覆盖（`_test_gui_search_page_fake.py`）
FakeDB 仅实现 `get_messages(user, limit, offset)`、`list_message_chats()`，记录调用次数与会话维度。覆盖：
1. 页面成功接收注入 FakeDB，下拉按注入会话填充。
2. 不注入 db 时旧调用方式兼容，保留演示会话。
3. 输入关键词后创建并启动真实运行的 Worker，且 Worker 使用注入 db。
4. 正常搜索展示结果，行数正确，完成后引用清理。
5. 无匹配：空结果、`命中 0`，不误判为失败。
6. 空关键词：提示错误、不启动 Worker、不读取消息。
7. 指定会话：`worker.chats == [显示名]`，结果与数据源调用均不含其他会话。
8. 全部会话：`worker.chats is None`。
9. 日期范围正确传递到 Worker。
10. 搜索期间重复点击：先确认已进入阻塞位置，第二次 `_start()` 未新建 Worker，原 Worker 仍是唯一活动 Worker；`finally` 释放并等待结束。
11. 运行期间取消：确认进入阻塞后再 `_cancel()`；释放阻塞、等待结束后显示“已取消”，恢复搜索按钮、禁用取消按钮。
12. 部分失败：保留成功结果，标签提示失败会话标识。
13. 整体异常：显示错误并恢复搜索按钮。
14. `(0,0)` 未知进度处理器不除零、不抛异常；真实未知进度搜索正常完成。
15. 已知进度：Worker 启动前挂接进度监听，完成进度为 `(1,1)`，无连接时机竞争。
16. 同一页面连续两次搜索无冲突，引用最终清理。
17. 页面关闭：确认进入阻塞后再 `request_close()`，关闭请求被拦截；释放阻塞并等待 Worker 退出，关闭后无遗留运行 Worker。
18. 连续搜索结果清理：首次命中一条，第二次零命中后表格为空、`self._results` 清空、导出按钮禁用、统计零命中。

测试使用真实 `QApplication` 与 `worker.start()`；线程等待带超时；阻塞用例用 `threading.Event` + `try/finally`，`release` 置位与线程等待都在 `finally` 清理流程中执行；只有确认线程结束后才交由页面清理，超时未结束会明确判失败并输出运行状态，不销毁仍在运行的 QThread。

## 七、实际测试命令与结果（本轮实跑，2026-11-11）
环境变量：`QT_QPA_PLATFORM=offscreen`、`GUI_TEST_MODE=1`。六组脚本均不使用 unittest 跳过机制，skipped 均为 0。
- `python -u _test_gui_search_page_fake.py`：**54 passed, 0 failed, 0 skipped**，exit 0。
- `python -u _test_gui_search_worker.py`：**75 passed, 0 failed, 0 skipped**，exit 0。
- `python -u _test_gui_search.py`（搜索页既有回归）：**19 passed, 0 failed, 0 skipped**，exit 0。
- `python -u _test_gui_main.py`（主窗口既有回归）：**31 passed, 0 failed, 0 skipped**，exit 0。
- `python -u _test_search_service.py`（服务层回归）：**42 passed, 0 failed, 0 skipped**，exit 0。
- `python -u _test_search.py`（CLI 搜索回归）：**17 passed, 0 failed, 0 skipped**，exit 0。该脚本会在当前工作目录写出 `_test_search_out.html`/`_test_search_out2.html`；本轮项目根目录在当前权限模式下禁止新建文件，故将工作目录置于 `%TEMP%` 后运行（脚本内部已把项目根目录加入 `sys.path`），未改动测试源码。
- `python -m py_compile gui/pages/search_page.py gui/workers/search_worker.py _test_gui_search_page_fake.py`：exit 0，编译通过。

### 完整终端输出（本轮实跑日志，随交付附件一并提供）
项目根目录及 `analysis\` 子目录在当前权限模式下禁止新建文件，完整日志未写入仓库，改存于交付附件 `acceptance_logs\`：
- `01_page_fake.txt` ← `python -u _test_gui_search_page_fake.py`
- `02_worker.txt` ← `python -u _test_gui_search_worker.py`
- `03_search.txt` ← `python -u _test_gui_search.py`
- `04_main.txt` ← `python -u _test_gui_main.py`
- `05_service.txt` ← `python -u _test_search_service.py`
- `06_cli.txt` ← `python -u _test_search.py`（工作目录 `%TEMP%`）
- `07_py_compile.txt` ← `python -m py_compile ...`（exit 0，无输出）

### 源码与配置改动核查（本轮）
- 当前环境未安装 `git` 可执行文件（`git` 不在 PATH，常见安装目录亦未找到），`.git` 目录存在但无法执行 `git status` 或 diff 比对；文件修改时间核查仅作为辅助证据，不等同于严格的版本差异检查。本轮经修改时间比对：仅 `phase8_search_page_acceptance.md` 被修改，`search_page.py`、`search_worker.py`、`search.py`、`main_window.py`、`wechatauto/db.py` 及各测试文件修改时间均早于本轮，未被改动。
- 本轮未修改任何业务源码、测试源码、配置文件或项目结构；未执行 commit/push。

## 八、未解决问题及边界说明
- **尚未进行人工视觉验收**：以上均为 offscreen 环境下的自动化交互/信号测试，未在真实可见窗口中核对配色、间距、字体与进度条动画观感。
- **尚未接入真实数据库**：真实 WeChatDB 的创建入口、线程归属、线程安全、关闭方法、共享与释放策略仍未核实；本阶段 FakeDB 由测试代码管理，页面未创建/关闭真实连接。注意：构造期下拉读取一次 `list_message_chats()`、Worker 线程搜索时也可能调用同一 db，这只是 FakeDB 阶段的测试安排，不能据此认定真实数据库连接可跨线程共享；真实连接的创建线程、使用线程与关闭方式必须单独审查。

### 验收审查记录的三项必须保留边界（不要求本轮改源码，进入真实数据库阶段前须重新处理）
1. **会话标识与显示名称映射**：当前下拉通过 `addItem(display, display)` 把显示名称同时作为数据值，页面传给 Worker 的是显示名称，而非数据库内部稳定标识。FakeDB 场景下重名/空名/改名不出现问题；接入真实数据库时必须明确区分 `username`（稳定会话标识）与 `display_name`（用户可读名称），不得把当前 FakeDB 的名称映射方式直接照搬到真实数据库架构。
2. **真实连接线程归属未定**：构造期在 GUI 线程调用 `list_message_chats()`，搜索时 Worker 线程再调用数据库接口；FakeDB 可接受这种安排，但真实数据库连接未必允许主线程与工作线程共用。真实数据库阶段必须重新确定连接创建、使用、关闭的线程归属，不能因 FakeDB 测试通过就直接传入真实 db 对象。
3. **主窗口关闭链路尚未完整验证**：第 17 项覆盖的是 SearchPage 自身的关闭请求拦截与 Worker 清理；主窗口与页面之间的完整关闭交互仍需结合真实主窗口在后续集成测试中覆盖，不构成当前 FakeDB 阶段的阻塞项。

- 单会话 `search_in_chat()` 执行期间无即时取消能力（服务层会话粒度限制），取消在当前会话返回后生效。
- 导出 HTML 路径沿用既有 `render_search_html`，本轮未改动其模板与样式。
- **证据边界**：六组测试的通过数与退出码以本轮实跑为准，完整终端输出见附件日志；Git 不可用，修改时间核查仅为辅助证据，不代表已完成严格的版本 diff。

## 九、禁止范围核查
本轮未修改 `search.py`、`wechatauto/db.py`、`SearchWorker`、主窗口、其他页面与 CLI；未连接真实微信数据库、未创建真实 WeChatDB 实例；未改变 Worker 信号定义；未修改 GUI 主题与布局；未开始真实数据库接入阶段。

## 十、本轮最终验收结论
- 报告文字修正：第 12 行 `entered.wait(3000)` 已更正为 `entered.wait(3.0)`；`QThread.wait(3000)`（毫秒）保持不变。
- 六组回归全部本轮实跑通过：54 / 75 / 19 / 31 / 42 / 17，均 0 failed、0 skipped；`py_compile` exit 0。
- 失败/跳过/未验证项：自动化测试无失败、无跳过。未验证项仅为两类后续阶段工作——人工视觉观感验收、真实数据库接入；另 CLI 测试因根目录新建文件被环境拒绝，临时改在 `%TEMP%` 工作目录运行，属环境权限限制，非被测代码缺陷。
- 线程收尾：各用例线程均在测试内等待结束后清理，本轮无遗留运行中的 Worker/QThread。
- **冻结条件判定**：第二步 C（SearchPage 接入注入 db，FakeDB 阶段）满足冻结条件，经审查批准冻结；可作为后续真实数据库接入的基线。上述三项边界（会话标识映射、真实连接线程归属、主窗口关闭链路）须在真实数据库阶段重新处理，本轮停止，不自行进入下一阶段。
