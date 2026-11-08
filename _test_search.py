# -*- coding: utf-8 -*-
"""search.py 虚构测试。"""
import os, sys, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from search import search_in_chat, render_search_html, _ts_to_date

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

# 清理
for f in ["_test_search_out.html", "_test_search_out2.html"]:
    try: os.remove(f)
    except: pass

print("\n结果: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
