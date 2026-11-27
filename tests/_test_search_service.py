# -*- coding: utf-8 -*-
"""search.py 服务可靠性改造独立测试（FakeDB，不连接真实数据库）。"""
import os, sys, threading, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from search import search_in_chat, search_all_chats

passed = failed = 0
def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1; print("  OK  %s" % name)
    else:
        failed += 1; print("  FAIL %s  %s" % (name, detail))


def msg(local_id, content, ts, sender="张三", mtype="text", username="u1"):
    return {"local_id": local_id, "shard": "s.db", "type": mtype,
            "content": content, "sender_username": sender,
            "create_time": ts, "username": username}


class FakeDB:
    """仅实现 search.py 实际调用的 get_messages / list_message_chats，并记录调用次数。"""
    def __init__(self, chats):
        # chats: {username: {"name": str, "msgs": list, "fail_pages": set, "fail_all": bool}}
        self._chats = chats
        self.list_calls = 0
        self.msg_calls = 0
    def list_message_chats(self):
        self.list_calls += 1
        return [{"username": u, "name": v.get("name", u)} for u, v in self._chats.items()]
    def get_messages(self, user, limit=1000, offset=0):
        self.msg_calls += 1
        c = self._chats.get(user)
        if c is None:
            raise OSError("unknown user")
        if c.get("fail_all"):
            raise OSError("read fail")
        if offset in c.get("fail_pages", set()):
            raise OSError("page read fail")
        return c["msgs"][offset:offset + limit]


base = int(datetime.datetime(2026, 1, 1).timestamp())

# 1. 正常搜索
db = FakeDB({"u1": {"name": "张三", "msgs": [
    msg(1, "开会 hello", base), msg(2, "无关", base + 100)]}})
r = search_in_chat(db, "u1", "hello")
check("正常搜索命中", r["matched"] == 1 and r["partial"] is False and r["error"] is None)

# 2. 无匹配
r = search_in_chat(db, "u1", "不存在的词")
check("无匹配 matched=0", r["matched"] == 0 and r["partial"] is False)

# 3. 空关键词（单会话）
r = search_in_chat(db, "u1", "")
check("空关键词 error=empty keyword", r["error"] == "empty keyword" and r["partial"] is False)

# 4. 多会话 + 时间倒序
db2 = FakeDB({"u1": {"name": "张三", "msgs": [msg(1, "hello 早", base)]},
              "u2": {"name": "李四", "msgs": [msg(2, "hello 晚", base + 86400)]}})
r = search_all_chats(db2, "hello")
check("多会话合并", r["matched"] == 2)
check("时间倒序", r["results"][0]["time"] == base + 86400)
check("正常 partial=False", r["partial"] is False and r["cancelled"] is False and r["failed_chats"] == [])

# 5. 分页搜索（page_size 小）
db3 = FakeDB({"u1": {"msgs": [msg(i, "hello", base + i) for i in range(5)]}})
r = search_in_chat(db3, "u1", "hello", page_size=2)
check("分页扫描 5 条", r["scanned"] == 5 and r["matched"] == 5)

# 6. max_scan 严格上限
# 6a. page_size=1000, max_scan=500，scanned 必须等于 500
db_big = FakeDB({"u1": {"msgs": [msg(i, "hello", base + i) for i in range(1000)]}})
r = search_in_chat(db_big, "u1", "hello", page_size=1000, max_scan=500)
check("max_scan=500 严格截断", r["scanned"] == 500 and r["scanned"] <= 500 and r["partial"] is False)

# 6b. page_size=2, max_scan=3，scanned 必须等于 3
r = search_in_chat(db3, "u1", "hello", page_size=2, max_scan=3)
check("max_scan=3 严格截断", r["scanned"] == 3 and r["scanned"] <= 3 and r["partial"] is False)

# 6c. max_scan=1，scanned 不得超过 1
r = search_in_chat(db3, "u1", "hello", max_scan=1)
check("max_scan=1 不超限", r["scanned"] <= 1 and r["partial"] is False)

# 6d. max_scan=0，不扫描任何消息
r = search_in_chat(db3, "u1", "hello", max_scan=0)
check("max_scan=0 不扫描", r["scanned"] == 0 and r["matched"] == 0)

# 6e. max_scan 大于实际数量，正常扫描全部
r = search_in_chat(db3, "u1", "hello", max_scan=10000)
check("max_scan 充足扫全", r["scanned"] == 5 and r["matched"] == 5)

# 7. 第一页读取失败
db4 = FakeDB({"u1": {"msgs": [], "fail_pages": {0}}})
r = search_in_chat(db4, "u1", "x")
check("首页失败 partial=True", r["partial"] is True and r["error"] is not None)

# 8. 中间页读取失败，保留已取得结果
db5 = FakeDB({"u1": {"msgs": [msg(1, "hello", base), msg(2, "hello", base + 1)], "fail_pages": {2}}})
r = search_in_chat(db5, "u1", "hello", page_size=1)
check("中间页失败保留结果", r["matched"] == 2 and r["partial"] is True)

# 9. 会话 A 失败、会话 B 成功；failed_chats 保存 username
db6 = FakeDB({"u1": {"name": "失败会话", "msgs": [], "fail_all": True},
              "u2": {"name": "成功会话", "msgs": [msg(2, "hello", base)]}})
r = search_all_chats(db6, "hello")
check("failed_chats 保存 username", r["failed_chats"] == ["u1"])
check("error 显示会话名", "失败会话" in r["error"])
check("成功会话结果保留", r["matched"] == 1)
check("partial=True", r["partial"] is True and r["cancelled"] is False)

# 10. 多会话分别失败
db7 = FakeDB({"u1": {"name": "A", "msgs": [], "fail_all": True},
              "u2": {"name": "B", "msgs": [], "fail_all": True}})
r = search_all_chats(db7, "x")
check("多个失败会话", len(r["failed_chats"]) == 2 and r["partial"] is True)

# 10b. 同名不同 username，failed_chats 可区分
db_dup = FakeDB({"u1": {"name": "同名", "msgs": [], "fail_all": True},
                 "u2": {"name": "同名", "msgs": [], "fail_all": True}})
r = search_all_chats(db_dup, "x")
check("同名不同 username 可区分", r["failed_chats"] == ["u1", "u2"])

# 10c. name 缺失/None/空字符串时错误描述回退 username
for u, name in (("u9", None), ("u10", "")):
    db_noname = FakeDB({u: {"name": name, "msgs": [], "fail_all": True}})
    r = search_all_chats(db_noname, "x")
    check("name=%r 回退 username" % name, r["failed_chats"] == [u] and u in r["error"])
db_noname = FakeDB({"u9": {"msgs": [], "fail_all": True}})
r = search_all_chats(db_noname, "x")
check("name 键缺失回退 username", r["failed_chats"] == ["u9"] and "u9" in r["error"])

# 11. 会话之间取消
ev = threading.Event()
db8 = FakeDB({"u1": {"name": "A", "msgs": [msg(1, "hello", base)]},
              "u2": {"name": "B", "msgs": [msg(2, "hello", base + 1)]}})
ev.set()
r = search_all_chats(db8, "hello", cancel_event=ev)
check("开始前取消 cancelled=True", r["cancelled"] is True and r["partial"] is True)
check("取消不开始新会话", r["matched"] == 0)

# 12. 搜索开始前已取消（chats 非空）
ev2 = threading.Event(); ev2.set()
r = search_all_chats(db8, "hello", cancel_event=ev2)
check("前置取消无结果", r["results"] == [] and r["error"] == "搜索已取消")

# 13. 不传 cancel_event 旧调用兼容
r = search_all_chats(db2, "hello")
check("旧调用无 cancel_event", "cancelled" in r and r["cancelled"] is False)

# 14. 所有会话完成后才收到取消
ev3 = threading.Event()
r = search_all_chats(db2, "hello", cancel_event=ev3)
check("完成后未取消", r["cancelled"] is False and r["matched"] == 2)

# 15. scanned/matched 累计正确
check("scanned 累计", r["scanned"] == 2)

# 16. 会话间取消：第一会话完成后置位，第二会话不开始，已取得结果保留
ev4 = threading.Event()
db9 = FakeDB({"u1": {"name": "A", "msgs": [msg(1, "hello", base)]},
              "u2": {"name": "B", "msgs": [msg(2, "hello", base + 1)]}})
orig = FakeDB.get_messages
def get_with_cancel(self, user, limit=1000, offset=0):
    if user == "u1":
        ev4.set()  # 第一会话执行期间收到取消，但当前会话不中断
    return orig(self, user, limit=limit, offset=offset)
FakeDB.get_messages = get_with_cancel
r = search_all_chats(db9, "hello", cancel_event=ev4)
FakeDB.get_messages = orig
check("会话期间取消：当前会话完成", r["matched"] == 1)
check("后续会话不再开始", "B" not in [x["chat"] for x in r["results"]])
check("取消状态标记", r["cancelled"] is True and r["partial"] is True)

# 17. 旧调用字段仍可用（CLI 兼容）
for k in ("results", "scanned", "matched", "elapsed"):
    check("旧字段存在: " + k, k in r)

# 18. 跨会话空关键词：不调用数据源，返回输入错误状态
for kw in ("", " ", "\t"):
    db_ec = FakeDB({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    r = search_all_chats(db_ec, kw)
    check("空关键词 [%r] 不查数据源" % kw,
          db_ec.list_calls == 0 and db_ec.msg_calls == 0)
    check("空关键词 [%r] 状态字段" % kw,
          r["results"] == [] and r["scanned"] == 0 and r["matched"] == 0
          and r["error"] == "empty keyword" and r["partial"] is False
          and r["failed_chats"] == [] and r["cancelled"] is False)

print("\n结果: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
