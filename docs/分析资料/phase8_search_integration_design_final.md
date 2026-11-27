# 第八阶段第二步：搜索适配层开发前最终设计

> 本轮仅设计，未修改源码、未新增测试、未连接真实数据库。结论以 
>
> search.py/search_page.py/search_worker.py
>
>  实际源码为依据。

## 〇、本轮读取文件



* search.py

* gui/pages/search\_page.py

* gui/workers/search\_worker.py

* gui/workers/export\_worker.py（参照 Worker 生命周期模式）

* gui/config.py

* gui/main\_window.py



***

## 一、搜索异常处理（基于源码核实）

### 1.1 当前真实行为

`search_in_chat()`（search.py 第 44-48 行）：



```
while scanned < max_scan:
    try:
        page = db.get_messages(user, limit=page_size, offset=offset)
    except Exception:
        break
```



* `db.get_messages()` 抛异常时：**直接 break，异常不向上抛出**。

* 已收集到本会话的 results 保留在本地列表中，函数照常走到第 81-86 行返回正常字典。

* 返回字典结构：`{"results", "scanned", "matched", "elapsed"}`，**无错误字段、无完整性标记**。

* 因此 GUI 无法从返回值区分 "扫描正常结束" 与 "中途读取失败中断"。

`search_all_chats()`（第 100-105 行）：



* 逐会话调用 `search_in_chat()`，单会话失败被内层吞掉后，**继续搜索下一个会话**。

* 最终合并所有已取得结果，按时间倒序排序（第 107 行）。

* 最终字典同样无错误 / 部分成功标记。

### 1.2 缺陷判定

**这是缺陷**：当前实现可能把 "搜索中途因数据库读取异常而不完整" 伪装成正常完成。GUI 只会看到 matched/scanned，无法识别结果缺失。不得以 "现有行为" 作为合理设计。

### 1.3 改造方案比较（仅设计，不改源码）



| 方案                  | 做法                                                                              | 兼容性                   | 修改范围                      | GUI 处理难度       | 结果保留          |
| ------------------- | ------------------------------------------------------------------------------- | --------------------- | ------------------------- | -------------- | ------------- |
| A. 返回结构增加错误状态与完整性标记 | `search_in_chat` / `search_all_chats` 返回值增加 `error`、`partial`、`failed_chats` 字段 | 向后兼容：旧调用方忽略新字段        | 改 search.py 返回组装；适配层读取新字段 | 低：按状态字段分支展示    | 保留已取得结果       |
| B. 读取异常向上抛出         | 去掉内层 except，异常冒泡到适配层                                                            | 破坏现有静默行为；CLI 调用方需同步处理 | 改 search.py 异常路径；所有调用点加捕获 | 中：异常路径需适配层统一兜底 | 抛出前结果在会话内可能丢失 |
| C. 独立结果对象 / 状态枚举    | 定义 `SearchResult{status: ok/partial/failed, results, stats, errors}`            | 改动最大，调用方需适配新类型        | search.py + 适配层 + GUI 展示层 | 中高：需新的数据映射     | 可结构化保留部分结果    |

**推荐：方案 A。**

理由：向后兼容、不丢弃已取得结果、GUI 只需读取新增状态字段即可区分完整 / 部分 / 失败；修改范围集中在 search.py 返回组装与适配层。方案 B 会在异常时丢失会话内已扫描结果且影响 CLI；方案 C 过度工程化，当前阶段不必要。

方案 A 建议新增字段（设计，未实现）：



* `error: str | None`：本会话 / 全局错误描述。

* `partial: bool`：是否存在被跳过的失败会话或中断的分页。

* `failed_chats: list[str]`：读取失败的会话名列表。



***

## 二、取消机制

### 2.1 现状



* `search_in_chat()`、`search_all_chats()` 均无取消参数（源码已核实）。

* 现有 Worker 的 `threading.Event` 只在演示循环中检查（search\_worker.py 第 57、74 行）。

### 2.2 方案比较



| 方案                                                  | 做法                                           | 对 search.py 修改    | 是否复制业务逻辑                       | 统计 / 顺序            | 取消时结果            |
| --------------------------------------------------- | -------------------------------------------- | ----------------- | ------------------------------ | ------------------ | ---------------- |
| A. 在 `search_all_chats()` 内增加取消检查                   | 函数签名增加 `cancel_event`，会话循环间检查                | 改 search.py 主遍历循环 | 否，复用原有统计与排序                    | 保留原有扫描 / 命中统计与时间倒序 | 已收集结果可由适配层决定是否回传 |
| B. Worker 自己遍历会话，逐个调 `search_in_chat()`，会话间检查 Event | Worker 复刻 `search_all_chats` 的遍历 / 合并 / 排序逻辑 | 不改 search.py      | **是**：跨会话合并、排序、统计在 Worker 重复一份 | 需自行复现倒序与统计         | 会话间可停            |

**推荐：方案 A。**

理由：方案 B 在 Worker 复制跨会话遍历、合并、排序、统计，属于重复业务逻辑，与 "不复制业务逻辑" 原则冲突。方案 A 只在现有会话循环间插入 Event 检查，统计与排序仍由 search.py 负责。

### 2.3 取消粒度（必须明确）



* 取消只能发生在**会话之间**（`search_all_chats` 遍历下一个会话之前）。

* 单个 `search_in_chat()` 执行期间（其内部 `get_messages` 分页循环）**当前没有中断能力**，不能描述为即时取消。

* 不得用 sleep 或人为延迟实现取消；取消仅靠 Event 布尔标志在循环点检查。

* 取消发生时：已取得结果按适配层约定处理（建议回传 "已收集 + 状态 = cancelled"），不丢弃已有结果。



***

## 三、搜索结果契约

### 3.1 现有 `search_all_chats()` 返回结构（源码第 108-113 行，已核实）



| 字段             | 存在      | 说明               |
| -------------- | ------- | ---------------- |
| `results`      | 是       | 命中消息列表，按 time 倒序 |
| `scanned`      | 是       | 累计扫描条数           |
| `matched`      | 是       | 结果条数             |
| `elapsed`      | 是       | 耗时秒（round 2 位）   |
| `error`        | **不存在** | —                |
| `partial`      | **不存在** | —                |
| `failed_chats` | **不存在** | —                |
| 各会话独立统计        | **不存在** | 仅全局累计            |

### 3.2 推荐 GUI 内部结果契约（设计，未实现）

Worker 向页面交付统一状态枚举：



* `ok`：完整成功，有或无结果。

* `empty`：成功但命中 0 条。

* `partial`：部分会话 / 分页失败，带回已取得结果与失败会话列表。

* `failed`：整体失败，无可用结果。

* `cancelled`：用户取消，带回取消前已收集结果（如有）。

对应内部结构（适配层组装，不改变 Worker 已有 Signal 类型）：



```
status: "ok" | "empty" | "partial" | "failed" | "cancelled"
results: list[dict]          # 与现有 result_ready(list) 对齐
stats: {"matched": N, "scanned": M, "elapsed": S}
errors: list[str]            # 失败会话/错误描述，可空
```



***

## 四、GUI 适配层模块关系



```
SearchPage → SearchWorker → 搜索适配层(新增薄封装) → search.py
```

### 4.1 页面参数收集（search\_page.py 现有控件）



* 关键词：`kw_edit.text().strip()`（第 86 行）。

* 会话范围：`chat_combo.currentData()`，`None`= 全部，否则单会话名（第 102-103 行）；真实接入后会话列表需由数据源填充，不再写死第 44 行。

* 日期：`start_date`/`end_date` 转 `"yyyy-MM-dd"`（第 100-101 行）。

### 4.2 Worker 契约（信号签名冻结）

保留现有 Signal：`progress(int,int)`、`log(str)`、`result_ready(list)`、`finished_ok(dict)`、`failed(str)`、`cancelled()`。



* Worker 构造仍接收 keyword、chats、date\_start、date\_end；搜索服务通过**依赖注入**传入（抽象接口，尚未接入真实数据库）。

* Worker 不在页面暴露 db 对象；页面不管理数据库连接。

### 4.3 适配层职责



* 接收 Worker 调用，映射到 `search_all_chats(db_provider, keyword, chats, start, end, msg_type)`。

* 把 search.py 结果 dict 转换为 GUI 展示行（会话 / 发送者 / 时间 / 类型 / 内容，对齐现有 `_on_results` 第 135-144 行字段）。

* 统计经 `finished_ok(dict)` 回传 matched/scanned。

* 错误与部分结果：按状态映射到 `failed(str)` / `finished_ok` 附带 errors；partial 在状态文案中提示。

### 4.4 取消与清理



* 页面 `_cancel()` → `worker.cancel()`（第 123-125 行）；Event 在会话粒度检查。

* Worker 结束经 `QThread.finished` → `_on_thread_finished` → `deleteLater`、引用置 None（第 163-167 行），沿用现有链路，不新增机制。



***

## 五、FakeDB 测试设计（仅模拟 search.py 已证实调用的方法）

FakeDB 只实现：`get_messages(user, limit, offset)`、`list_message_chats()`。不添加其他未证实方法。



| #  | 测试目的             | 模拟条件                                | 预期（现状行为）                                                     | 改造后预期（方案 A）                       |
| -- | ---------------- | ----------------------------------- | ------------------------------------------------------------ | --------------------------------- |
| 1  | 正常搜索             | 返回含关键词消息                            | 命中并填表，matched>0                                              | 同左，status=ok                      |
| 2  | 无匹配              | 返回不含关键词消息                           | matched=0                                                    | status=empty                      |
| 3  | 空关键词             | 不传关键词                               | search.py 返回 `error:"empty keyword"`（第 36 行），Worker 走 failed | 同左                                |
| 4  | 多会话              | list\_message\_chats 多会话            | 结果合并、时间倒序                                                    | status=ok                         |
| 5  | 数据库分页            | get\_messages 分批返回                  | offset 翻页取尽                                                  | 同左                                |
| 6  | 达 max\_scan      | 持续返回页，扫描超 500000                    | 循环按 max\_scan 停止                                             | 同左                                |
| 7  | 第一页读取失败          | 首个 get\_messages 抛 OSError          | **当前：break，返回空结果字典，无错误标记（缺陷）**                               | partial/failed 并提示失败会话            |
| 8  | 中间页读取失败          | 第二页起抛异常                             | 当前：保留前页结果，静默中断，无标记                                           | 标记 partial，保留已取得结果                |
| 9  | 某会话失败后其他会话       | 会话 A 抛异常，会话 B 正常                    | 当前：A 被跳过，B 结果保留，全局无失败记录                                      | failed\_chats 记录 A，status=partial |
| 10 | 会话之间取消           | 遍历到第 2 个会话前置 Event                  | 现状演示 Worker 可取消；真实 search.py 无取消参数，**待方案 A 落地**              | 会话间停止，回传已收集结果，status=cancelled    |
| 11 | 单会话期间取消          | get\_messages 分页循环内置位 Event         | **当前无中断能力，无法及时停止**                                           | 方案 A 会话级仍不可中断，仅会话间可停              |
| 12 | 结束后取消            | 任务完成后再 cancel                       | 无副作用                                                         | 同左                                |
| 13 | 连续两次搜索           | 前一 Worker finished 清理后再起            | 引用清空，新 Worker 独立                                             | 同左                                |
| 14 | 取消后重搜            | 取消上一任务后重新搜索                         | 清理完成前禁止启动（第 93-98 行）                                         | 同左                                |
| 15 | Worker 异常后清理     | run () 抛异常走 failed                  | `_on_thread_finished` 清理引用                                   | 同左                                |
| 16 | 主窗口关闭时 Worker 运行 | closeEvent 拦截 → cancel → 等 finished | 沿用现有 request\_close 链路                                       | 同左                                |

注：现状吞异常的行为在测试 7/8/9 中必须如实反映为 "无错误标记"，不得写成现状已区分部分失败。



***

## 六、数据库对象生命周期（阻塞项，本轮不分析 db.py）

以下继续标记为未知，不得提出未经证实的真实创建方案：



1. 创建入口未知。

2. 线程归属未知。

3. 线程安全性未知。

4. 关闭方法未知。

5. 多任务共享策略未知。

6. 取消 / 异常时资源释放方式未知。

适配层可先定义抽象 db 提供方接口（依赖注入占位），但明确标注：**尚未接入真实数据库**。



***

## 七、最终结论

**结论：可以进入 GUI 适配层开发，但仅使用 FakeDB；暂不具备真实数据库接入条件。**

依据：GUI 页面 / Worker 信号与清理链路已就绪，search.py 可被函数级复用；但 db 生命周期 6 项未知，且异常静默吞掉属待改造缺陷，真实接入需先完成 db 公开接口核实与方案 A 改造。

### 已确认事实



* search.py 仅调用 db.get\_messages、db.list\_message\_chats。

* 异常被内层 except 吞掉，不上抛，无错误 / 完整性字段。

* 无内建取消；Worker 取消仅演示循环生效。

* 页面无分页控件，一次性填充结果表。

* Worker 信号签名与关闭清理链路已稳定。

### 尚未确认

db 构造 / 线程安全 / 关闭 / 共享 / 释放；真实会话列表来源；单会话长扫描可接受的取消粒度。

### 需要后续修改的源码及原因（设计阶段，本轮未改）



* search.py：方案 A 增加 error/partial/failed\_chats 与会话间取消检查。

* gui/workers/search\_worker.py：注入搜索服务、按状态映射信号（信号名与类型不变）。

* gui/pages/search\_page.py：真实会话列表、部分失败 / 取消状态展示。

### 后续开发顺序



1. FakeDB 适配层与测试（不接真实库）。

2. 核实 db.py 公开接口，明确生命周期。

3. search.py 方案 A 异常标记与会话级取消。

4. 接入真实 db 提供方。