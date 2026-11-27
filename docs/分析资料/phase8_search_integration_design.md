# 第八阶段第二步：搜索模块 GUI 接入设计

## 一、search.py 接口

### search\_in\_chat()

签名：`search_in_chat(db, user, keyword, chat_name="", start=None, end=None, msg_type=None, page_size=1000, max_scan=500000) -> dict`

返回：



```
{"results": [{chat, username, sender, time, content, type, local_id, shard}],
 "scanned": N, "matched": M, "elapsed": seconds}
```

空关键词返回 `error: "empty keyword"`。无内建取消机制。

### search\_all\_chats()

签名：`search_all_chats(db, keyword, chats=None, start=None, end=None, msg_type=None)`

遍历所有会话调用 search\_in\_chat。

## 二、GUI 搜索页现状

gui/pages/search\_page.py 当前为演示数据，信号 / Worker 框架已就绪。

## 三、SearchWorker 现状

gui/workers/search\_worker.py 为纯演示 QThread，信号设计与 ExportWorker 对称。

## 四、db 对象生命周期（关键风险）



* search\_in\_chat 需要 db 对象（WeChatDB 实例）

* 当前 GUI 不打开 db

* db 创建属于 wechatauto/db.py（红线，不分析）

* **未知**：db 是否线程安全、是否需要在 Worker 线程内创建

## 五、适配层设计



1. Worker.run () 内部创建 WeChatDB（与取消 / 清理同生命周期）

2. 调用 search\_all\_chats ()

3. 逐会话 emit progress + log

4. 结束后 db.close ()（如有）

5. 取消通过 threading.Event 在会话循环间检查

## 六、虚构测试

FakeDB mock get\_messages/list\_message\_chats，覆盖正常 / 空结果 / 异常 / 取消。