# -*- coding: utf-8 -*-
"""search.py 虚构测试。"""
import os, sys, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from search import search_in_chat, search_all_chats, render_search_html, _ts_to_date

# 伪造 db
class FakeDB:
    def __init__(self, msgs):
        # msgs: list of dicts，按 sort_seq DESC 排好
        self._msgs = msgs
    def get_messages(self, user, limit=20, offset=0):
        return self._msgs[offset:offset+limit]

passed = failed = 0
def check(name, cond, detail=""):
    global passed, failed
    if cond: passed += 1; print("  OK  %s" % name)
    else: failed += 1; print("  FAIL %s  %s" % (name, detail))

# 构造 100 条消息
base_ts = int(datetime.datetime(2026, 1, 1).timestamp())
msgs = []
for i in range(100):
    ts = base_ts + i * 86400  # 每天一条
    msgs.append({
        "local_id": i,
        "shard": "msg_0.db",
        "type": "文本" if i % 3 else "图片",
        "content": f"这是第{i}条消息 hello world",
        "create_time": ts,
        "sender_username": "wxid_a",
    })
# 加几条特殊的
msgs[10]["content"] = "苹果 APPLE banana"
msgs[20]["content"] = "Apple Pie"
msgs[50]["content"] = "特殊字符 !@#$%^&*()"

db = FakeDB(msgs)

print("=== 搜索测试 ===")

# 1. 中文搜索
r = search_in_chat(db, "u", "第5条", chat_name="测试")
check("1 中文搜索", r["matched"] == 1 and "第5条" in r["results"][0]["content"], str(r["matched"]))

# 2. 大小写不敏感
r = search_in_chat(db, "u", "apple")
check("2 大小写不敏感", r["matched"] == 2, str(r["matched"]))

# 3. 空关键词
r = search_in_chat(db, "u", "")
check("3 空关键词", "error" in r)

# 4. 无匹配
r = search_in_chat(db, "u", "不存在的词xyz123")
check("4 无匹配", r["matched"] == 0)

# 5. 特殊字符
r = search_in_chat(db, "u", "!@#")
check("5 特殊字符", r["matched"] == 1, str(r["matched"]))

# 6. 时间范围
r = search_in_chat(db, "u", "第", start="2026-01-10", end="2026-01-20")
check("6 时间过滤", r["matched"] == 10, str(r["matched"]))

# 7. 类型过滤
r = search_in_chat(db, "u", "第", msg_type="文本")
check("7 类型过滤", r["matched"] == 63, str(r["matched"]))

# 8. 分页遍历（100条，page_size=10）
r = search_in_chat(db, "u", "第", page_size=10)
check("8 分页遍历", r["scanned"] == 100, str(r["scanned"]))

# 9. HTML 生成
r = search_in_chat(db, "u", "hello", chat_name="测试")
out = render_search_html(r, "hello", "_test_search_out.html")
check("9 HTML生成", os.path.isfile(out))
with open(out, encoding="utf-8") as f:
    h = f.read()
check("9b HTML含高亮", "<mark>hello</mark>" in h)

# 10. HTML 注入防护
bad = FakeDB([{"local_id": 0, "type": "文本", "content": "<script>alert(1)</script>",
               "create_time": base_ts, "sender_username": "x", "shard": "s"}])
r = search_in_chat(bad, "u", "script")
render_search_html(r, "script", "_test_search_out2.html")
with open("_test_search_out2.html", encoding="utf-8") as f:
    h = f.read()
check("10 HTML转义", "<script>alert" not in h)

# 11. 跨会话搜索
class MultiChatDB:
    """模拟多会话数据库。"""
    def __init__(self):
        self.chats = {
            "chat1": [{"local_id": i, "shard": "s1", "type": "文本",
                        "content": "吃饭了吗" if i < 2 else "天气不错",
                        "create_time": base_ts + i*1000, "sender_username": "a"}
                       for i in range(5)],
            "chat2": [{"local_id": i, "shard": "s2", "type": "文本",
                        "content": "去吃饭" if i == 0 else "别的",
                        "create_time": base_ts + i*2000, "sender_username": "b"}
                       for i in range(3)],
            "chat3": [{"local_id": i, "shard": "s3", "type": "文本",
                        "content": "没有关键词",
                        "create_time": base_ts + i*3000, "sender_username": "c"}
                       for i in range(3)],
        }
    def get_messages(self, user, limit=1000, offset=0):
        return self.chats[user][offset:offset+limit]

mdb = MultiChatDB()
chat_list = [
    {"username": "chat1", "name": "群一"},
    {"username": "chat2", "name": "群二"},
    {"username": "chat3", "name": "群三"},
]
r = search_all_chats(mdb, "吃饭", chats=chat_list)
check("11 跨会话命中数", r["matched"] == 3, str(r["matched"]))
chats_hit = set(x["username"] for x in r["results"])
check("11b 跨会话不混淆", chats_hit == {"chat1", "chat2"}, str(chats_hit))
check("11c 跨会话扫描数", r["scanned"] == 11, str(r["scanned"]))

# 12. 异常消息隔离（单条 get_messages 抛异常不中断）
class BrokenDB:
    def get_messages(self, user, limit=1000, offset=0):
        if offset == 0:
            raise RuntimeError("模拟数据库错误")
        return []
r = search_in_chat(BrokenDB(), "u", "测试")
check("12 异常隔离", r["matched"] == 0 and r["scanned"] == 0)

# 13. 非字符串 content 不崩溃
class MixedTypeDB:
    def get_messages(self, user, limit=1000, offset=0):
        return [
            {"local_id": 0, "type": "文本", "content": "吃饭了吗", "create_time": base_ts, "sender_username": "a", "shard": "s"},
            {"local_id": 1, "type": "图片", "content": None, "create_time": base_ts, "sender_username": "a", "shard": "s"},
            {"local_id": 2, "type": "图片", "content": "", "create_time": base_ts, "sender_username": "a", "shard": "s"},
            {"local_id": 3, "type": "图片", "content": {"md5": "abc"}, "create_time": base_ts, "sender_username": "a", "shard": "s"},
            {"local_id": 4, "type": "图片", "content": ["item1", "item2"], "create_time": base_ts, "sender_username": "a", "shard": "s"},
            {"local_id": 5, "type": "图片", "content": b"\x00\x01", "create_time": base_ts, "sender_username": "a", "shard": "s"},
            {"local_id": 6, "type": "图片", "content": 12345, "create_time": base_ts, "sender_username": "a", "shard": "s"},
            {"local_id": 7, "type": "文本", "content": "去吃饭", "create_time": base_ts, "sender_username": "a", "shard": "s"},
        ]
r = search_in_chat(MixedTypeDB(), "u", "吃饭")
check("13 非字符串不崩溃", r["matched"] == 2, str(r["matched"]))

# 14. 跨会话中一个会话有异常，其他会话正常
class MixedChatDB:
    def get_messages(self, user, limit=1000, offset=0):
        if user == "bad":
            return [{"local_id": 0, "type": "文本", "content": {"weird": 1}, "create_time": base_ts, "sender_username": "x", "shard": "s"}]
        return [{"local_id": 0, "type": "文本", "content": "正常吃饭", "create_time": base_ts, "sender_username": "y", "shard": "s"}]
r = search_all_chats(MixedChatDB(), "吃饭", chats=[{"username": "bad", "name": "异常"}, {"username": "good", "name": "正常"}])
check("14 跨会话异常不扩散", r["matched"] == 1 and r["scanned"] == 2, str(r))

# 清理
for f in ["_test_search_out.html", "_test_search_out2.html"]:
    try: os.remove(f)
    except: pass

print("\n结果: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
