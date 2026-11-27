# -*- coding: utf-8 -*-
"""TXT/CSV/JSON 导出虚构测试。"""
import os, sys, csv, json, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from export import render_txt, render_csv, render_json

passed = failed = 0
def check(name, cond, detail=""):
    global passed, failed
    if cond: passed += 1; print("  OK  %s" % name)
    else: failed += 1; print("  FAIL %s  %s" % (name, detail))

chat = {"name": "测试群", "username": "test@chatroom"}
nick = {"wxid_a": "张三", "wxid_b": "李四"}
msgs = [
    {"local_id": 1, "type": "文本", "content": "你好世界", "create_time": 1700000000, "sender_username": "wxid_a"},
    {"local_id": 2, "type": "文本", "content": '含"引号",逗号,和换行\n第二行', "create_time": 1700000060, "sender_username": "wxid_b"},
    {"local_id": 3, "type": "图片", "content": "", "create_time": 1700000120, "sender_username": "wxid_a"},
]

tmp = tempfile.mkdtemp()

print("=== TXT ===")
out = render_txt(chat, msgs, nick, os.path.join(tmp, "test.txt"))
with open(out, encoding="utf-8") as f:
    t = f.read()
check("1 TXT生成", os.path.isfile(out))
check("2 TXT含会话名", "测试群" in t)
check("3 TXT含消息", "你好世界" in t)
check("4 TXT含发送者", "张三" in t)

print("=== CSV ===")
out = render_csv(chat, msgs, nick, os.path.join(tmp, "test.csv"))
with open(out, encoding="utf-8-sig") as f:
    rows = list(csv.reader(f))
check("5 CSV生成", os.path.isfile(out))
check("6 CSV表头", rows[0] == ["时间", "类型", "发送者", "内容"], str(rows[0]))
check("7 CSV行数", len(rows) == 4, str(len(rows)))
check("8 CSV字段数", all(len(r) == 4 for r in rows))
check("9 CSV引号转义", rows[2][3].startswith('含"引号"'), rows[2][3][:20])

print("=== JSON ===")
out = render_json(chat, msgs, nick, os.path.join(tmp, "test.json"))
with open(out, encoding="utf-8") as f:
    d = json.load(f)
check("10 JSON生成", os.path.isfile(out))
check("11 JSON可解析", isinstance(d, dict))
check("12 JSON消息数", len(d["messages"]) == 3)
check("13 JSON字段", set(d["messages"][0].keys()) == {"time", "type", "sender", "content"})
check("14 JSON中文", "你好世界" in d["messages"][0]["content"])
check("15 JSON空内容", d["messages"][2]["content"] == "")

# 16. TXT 时间格式
import datetime
ts = int(datetime.datetime(2026, 6, 15, 14, 30, 0).timestamp())
msgs_time = [{"local_id": 1, "type": "文本", "content": "时间测试", "create_time": ts, "sender_username": "wxid_a"}]
out_t = render_txt(chat, msgs_time, nick, os.path.join(tmp, "time.txt"))
with open(out_t, encoding="utf-8") as f:
    tt = f.read()
expected_time = "2026-06-15 14:30:00"
check("16 TXT时间格式", expected_time in tt, tt[:100])

# 17. CSV 实际换行不拆分记录
msgs_nl = [
    {"local_id": 1, "type": "文本", "content": "第一行\n第二行,带逗号", "create_time": 1700000000, "sender_username": "wxid_a"},
]
out_c = render_csv(chat, msgs_nl, nick, os.path.join(tmp, "nl.csv"))
with open(out_c, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.reader(f))
check("17 CSV换行不拆分", len(rows) == 2, "rows=%d" % len(rows))
check("17b CSV换行内容一致", rows[1][3] == "第一行\\n第二行,带逗号", repr(rows[1][3]))

import shutil
shutil.rmtree(tmp, ignore_errors=True)

print("\n结果: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
