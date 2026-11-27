# 第八阶段第二步：搜索模块 GUI 接入设计 v2

> 本报告仅基于实际源码核实，未确认项明确标注为未知，不做推断。

## 一、search.py 实际接口（源码依据）

### 1. search\_in\_chat —— search.py 第 24 行

签名：



```
search_in_chat(db, user, keyword: str, chat_name: str = "",
               start: Optional[str] = None, end: Optional[str] = None,
               msg_type: Optional[str] = None,
               page_size: int = 1000, max_scan: int = 500000) -> dict
```



* `db`：由调用方传入，函数内部不创建 db。

* `user`：会话标识（username）。

* 返回结构（第 81-86 行）：



```
{"results": [...], "scanned": N, "matched": M, "elapsed": seconds}
```



* results 元素字段（第 67-76 行）：chat, username, sender, time, content, type, local\_id, shard。

* 空关键词（第 35-37 行）：返回 `{"results": [], "scanned": 0, "matched": 0, "elapsed": 0, "error": "empty keyword"}`。

* 分页：内部按 `page_size` 循环 `db.get_messages(user, limit=page_size, offset=offset)`（第 46、77 行），这是数据库层分页，非 GUI 结果分页；函数一次性返回全部命中。

* 异常：第 47 行 `db.get_messages` 抛异常时 `break`，不向上抛出；函数本身未声明可抛异常类型。

* 取消：**无内建取消 / 中断参数**，循环之间不检查任何外部事件。

### 2. search\_all\_chats —— search.py 第 89 行

签名：



```
search_all_chats(db, keyword: str, chats: Optional[list] = None,
                 start: Optional[str] = None, end: Optional[str] = None,
                 msg_type: Optional[str] = None) -> dict
```



* 第 96 行：`chats is None` 时调用 `db.list_message_chats()`。

* 第 100-105 行：遍历 chats，逐个调用 search\_in\_chat，extend results。

* 第 107 行：按 `time` 倒序排序。

* 同样无取消参数。

### 3. db 对象被实际调用的方法（已核实）

在 search.py 中，对 db 的调用仅有：



* `db.get_messages(user, limit=..., offset=...)`（第 46、126 行）

* `db.list_message_chats()`（第 96 行）

未在 search.py 中调用 db 的关闭 / 连接方法。db 的构造、线程模型、关闭接口属于 wechatauto/db.py，本轮不分析、不修改。

### 4. get\_context /render\_search\_html（第 116、149 行）

上下文获取与 HTML 渲染，当前搜索页面未使用。

## 二、GUI 搜索页现状（search\_page.py 源码核实）



* 输入控件：`kw_edit`（QLineEdit，关键词，第 38-40 行）；`chat_combo`（QComboBox，会话范围，第 42-46 行，演示写死四个会话名）；`start_date`/`end_date`（QDateEdit，第 48-55 行）。

* 结果展示：`table`（QTableWidget，5 列：会话 / 发送者 / 时间 / 类型 / 内容，第 80-83 行）。

* 按钮与信号：`search_btn.clicked → _start`（第 60-61 行）；`cancel_btn.clicked → _cancel`（第 62-64 行）；`export_btn.clicked → _export`（第 65-67 行）。

* 分页交互：**无分页控件**，Worker 一次性返回全部结果，`_on_results`（第 131-144 行）整表填充。

* 演示数据位置：SearchWorker.ALL\_MSGS（search\_worker.py 第 18-24 行）；页面会话下拉写死（第 44 行）。

* 结果传递：Worker `result_ready(list)` → `_on_results` 填表；`finished_ok(dict)` → `_on_done` 显示 matched/scanned。

* 已有 HTML 导出：`_export`（第 186-194 行）import `render_search_html`（search.py 第 149 行），输出到 TEMP。

* 关闭 / 清理：`request_close()`（第 174-184 行）与 `_on_thread_finished()`（第 163-172 行），与导出页同构。

## 三、SearchWorker 现状（search\_worker.py）



* 构造：`__init__(self, keyword, chats, date_start=None, date_end=None, parent=None)`（第 26 行）。

* 信号：`progress(int,int)`、`log(str)`、`result_ready(list)`、`finished_ok(dict)`、`failed(str)`、`cancelled()`（第 10-15 行）。

* 取消：`threading.Event`，`cancel()`（第 32、34 行）。

* run () 第 47-81 行：遍历演示 ALL\_MSGS，emit 信号；异常走 `failed`。

* 信号签名冻结，接入真实后端时不允许改动。

## 四、数据库对象生命周期（未确认项，不做设计决定）

以下问题在现有 GUI 与 search.py 源码中**无法确认**，标记为未知：



1. db 对象由谁创建：未知（search.py 只接收外部传入，构造在 wechatauto/db.py，禁止分析）。

2. db 是否线程安全、能否在 QThread 内使用：未知。

3. db 的关闭方法名称与调用时机：未知（search.py 未调用关闭）。

4. 多次搜索是否复用同一 db 实例：未知。

5. 取消 / 异常时 db 资源如何释放：未知。

**因此本报告不指定 "Worker.run () 内创建 WeChatDB" 作为结论。** 接入前必须先完成一次独立的 db 生命周期核实（读取 wechatauto/db.py 公开接口、确认线程归属与关闭方法），在结论明确前，真实接入不得开工。

## 五、适配层设计（条件性，待 db 生命周期确认后落地）

### 5.1 数据流（业务逻辑复用 search.py，不复制）



1. 页面收集：keyword、chats（None = 全部）、date\_start、date\_end。

2. 构造 SearchWorker，沿用现有构造参数与信号。

3. Worker 内通过**依赖注入**获得一个已就绪的 db 提供方；db 的创建与归属在生命周期核实后确定，页面不直接持有 db 连接。

4. 调用 `search_all_chats(db, keyword, chats, start, end, msg_type)`。

5. 结果列表经 `result_ready(list)` 交页面展示；`finished_ok(dict)` 回传 scanned/matched。

6. 异常由 Worker try/except 转 `failed(str)`。

### 5.2 取消现状与缺口



* search.py 函数本身不支持中断。现有 Worker 的 cancel 只在演示循环中检查 Event。

* 接入真实搜索后，若需可取消，必须在会话粒度（search\_all\_chats 的 chats 循环之间）插入 Event 检查；单会话内部 get\_messages 分页循环无法中途打断。该限制需在接入方案中明确告知用户。

### 5.3 线程安全边界



* 不得在 GUI 主线程创建 / 使用 db。

* db 提供方、Worker 与页面之间只传不可变数据（dict/list），不跨线程传递 db 对象引用。

* 窗口关闭沿用现有 closeEvent → request\_close → cancel → finished 清理链路，不为搜索页新增机制。

## 六、虚构数据测试方案（FakeDB，接口已核实）

FakeDB 需实现 search.py 实际调用的两个方法：



* `get_messages(user, limit, offset)`：返回消息 dict 列表。

* `list_message_chats()`：返回 `[{"username": ..., "name": ...}]`。

覆盖场景：



1. 正常命中：FakeDB 返回含关键词消息，断言 result\_ready 字段与 search.py 输出结构一致。

2. 无结果：返回空列表，断言 matched=0、不报错。

3. 多页：get\_messages 分批返回，验证 offset 翻页直至取尽。

4. 异常：get\_messages 抛 OSError，验证 failed 信号、不崩溃。

5. 取消：在会话粒度置位 Event，验证 cancelled 信号与清理。

6. 连续多次搜索：前一 Worker finished 清理后再启动新 Worker，验证引用清空。

7. 窗口关闭：Worker 运行中 closeEvent 拦截，取消后清理。

测试使用临时 / Fake 对象，不连接真实数据库。

## 七、尚未确认、阻塞接入的问题



1. db 构造入口、线程归属、关闭接口（需读 db.py 公开接口确认，本轮未做）。

2. db 是否可在 Worker 线程内重复使用。

3. 单会话长扫描的可取消粒度是否可接受。

4. search.py 对 db 异常的静默 break 行为，GUI 侧是否需要区分 "数据库错误" 与 "无更多消息"。

## 八、禁止修改清单

wechatauto/db.py、export.py、search.py、gui/pages/search\_page.py、gui/workers/search\_worker.py、gui/main\_window.py、gui/config.py、已有测试文件。本轮未修改任何源码。