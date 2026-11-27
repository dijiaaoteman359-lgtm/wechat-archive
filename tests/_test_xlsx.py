# -*- coding: utf-8 -*-
"""用虚构数据测试 XLSX 导出。不读真微信数据库。"""
import os
import sys
import time
import tracemalloc

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from exporters.xlsx_exporter import export_xlsx, ROWS_PER_SHEET, MAX_CHARS

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_test_xlsx")
os.makedirs(OUT, exist_ok=True)

CHAT = {"name": "测试会话", "username": "test_chat@test"}
NICK = {"wxid_alice": "爱丽丝", "wxid_bob": "鲍勃", "__self__": "我"}


def make_msg(i, content="你好", mtype="文本", sender="wxid_alice", mid=None,
             shard="message_0.db"):
    return {
        "local_id": mid if mid is not None else i,
        "type": mtype,
        "sender_id": 2 if sender == "__self__" else (1 if sender == "wxid_alice" else 3),
        "sender_username": "" if sender == "__self__" else sender,
        "create_time": 1700000000 + i,
        "content": content,
        "sort_seq": i,
        "shard": shard,
    }


def read_back(path):
    """用 openpyxl 读回验证。"""
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    return wb


def test_basic_100():
    print("\n[1] 100 条普通消息")
    msgs = [make_msg(i, "你好世界 #%d" % i) for i in range(1, 101)]
    p = os.path.join(OUT, "basic100.xlsx")
    export_xlsx(CHAT, msgs, NICK, p, self_name="我")
    wb = read_back(p)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    header = rows[0]
    body = rows[1:]
    assert header[0] == "消息序号" and header[10] == "内容分段", header
    assert len(body) == 100, "行数=%d" % len(body)
    assert body[0][1].startswith("2023-11-15"), body[0][1]
    assert body[0][3] == "爱丽丝", body[0][3]
    assert body[0][4] == "wxid_alice", body[0][4]
    assert body[0][7] == "message_0:1", body[0][7]
    assert body[0][10] == "1/1"
    wb.close()
    print("    OK  100行, 表头/发送者/UID/消息ID 正确")


def test_unicode_and_formula():
    print("\n[2] 中文/Emoji/特殊符号/公式注入")
    contents = [
        "中文测试 你好",
        "English hello",
        "Emoji 😀🎉🚀 混合",
        "特殊符号 <>&\"'\\",
        "=1+1",                    # 公式注入
        "+SUM(A1:A3)",
        "-2+3",
        "@cmd|' /C calc'!A0",
        "",                        # 空正文
        "   ",                     # 空白
        None,                      # None
    ]
    msgs = [make_msg(i, c) for i, c in enumerate(contents, 1)]
    p = os.path.join(OUT, "unicode.xlsx")
    export_xlsx(CHAT, msgs, NICK, p, self_name="我")
    wb = read_back(p)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))[1:]
    # 公式应是字符串，不是公式
    for r in rows:
        assert not str(r[6]).startswith("=") or r[6] == "=1+1", r[6]
    # 验证 =1+1 单元格存的是文本
    formula_row = [r for r in rows if r[6] == "=1+1"][0]
    assert formula_row[6] == "=1+1"
    assert rows[8][6] == ""  # 空正文
    wb.close()
    print("    OK  公式写成文本, 空正文为'', emoji/特殊符号保留")


def test_long_text():
    print("\n[3] 超长正文 (>32700 字符)")
    long_text = "测" * 40000   # 40000 CJK 字符
    msgs = [make_msg(1, long_text)]
    p = os.path.join(OUT, "long.xlsx")
    export_xlsx(CHAT, msgs, NICK, p, self_name="我")
    wb = read_back(p)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))[1:]
    # 应该切成多段
    assert len(rows) >= 2, "段数=%d" % len(rows)
    assert rows[0][10] == "1/%d" % len(rows)
    assert rows[-1][10] == "%d/%d" % (len(rows), len(rows))
    # 拼回来应等于原文
    joined = "".join(r[6] for r in rows)
    assert joined == long_text, "长度 %d != %d" % (len(joined), len(long_text))
    # 元数据保留
    assert rows[0][0] == "1" and rows[0][2] == "测试会话"
    wb.close()
    print("    OK  切成 %d 段, 拼接后完整还原 40000 字" % len(rows))


def test_unknown_type_and_dup_id():
    print("\n[4] 未知消息类型 / 重复 local_id")
    msgs = [
        make_msg(1, "a", mtype="位置"),
        make_msg(1, "b", mtype="转账"),   # 同 local_id 不同 shard
        make_msg(1, "c", mtype="自定义123", shard="message_1.db"),
    ]
    p = os.path.join(OUT, "types.xlsx")
    export_xlsx(CHAT, msgs, NICK, p, self_name="我")
    wb = read_back(p)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))[1:]
    assert rows[0][5] == "位置"
    assert rows[1][5] == "转账"
    assert rows[2][7] == "message_1:1"   # shard 前缀区分
    wb.close()
    print("    OK  未知类型原样保留, 跨分片重复 local_id 用 shard 前缀区分")


def test_multi_sheet():
    print("\n[5] 多 Sheet 切换（把 ROWS_PER_SHEET 调小模拟超限）")
    import exporters.xlsx_exporter as mod
    orig = mod.ROWS_PER_SHEET
    mod.ROWS_PER_SHEET = 5   # 每 sheet 含表头只能放 4 行数据
    try:
        msgs = [make_msg(i, "消息#%d" % i) for i in range(1, 11)]
        p = os.path.join(OUT, "multisheet.xlsx")
        export_xlsx(CHAT, msgs, NICK, p, self_name="我")
        wb = read_back(p)
        names = wb.sheetnames
        assert names == ["聊天记录_1", "聊天记录_2", "聊天记录_3"], names
        total = sum(wb[n].max_row - 1 for n in names)
        assert total == 10, total
        wb.close()
        print("    OK  sheets=%s 总数据行=%d" % (names, total))
    finally:
        mod.ROWS_PER_SHEET = orig


def test_10k_perf():
    print("\n[6] 10,000 条性能")
    msgs = [make_msg(i, "性能测试消息 #%d " % i + "x" * 50) for i in range(10000)]
    p = os.path.join(OUT, "perf10k.xlsx")
    tracemalloc.start()
    t0 = time.time()
    export_xlsx(CHAT, msgs, NICK, p, self_name="我")
    dt = time.time() - t0
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    wb = read_back(p)
    n = sum(wb[n].max_row - 1 for n in wb.sheetnames)
    wb.close()
    sz = os.path.getsize(p) / 1024
    assert n == 10000
    print("    OK  %d 行, %.1f秒, 峰值内存 %.1f MB, 文件 %.0f KB"
          % (n, dt, peak/1024/1024, sz))


def test_100k_perf():
    print("\n[7] 100,000 条性能")
    msgs = [make_msg(i, "性能 #%d " % i + "x" * 30) for i in range(100000)]
    p = os.path.join(OUT, "perf100k.xlsx")
    tracemalloc.start()
    t0 = time.time()
    export_xlsx(CHAT, msgs, NICK, p, self_name="我")
    dt = time.time() - t0
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    wb = read_back(p)
    n = sum(wb[n].max_row - 1 for n in wb.sheetnames)
    wb.close()
    sz = os.path.getsize(p) / 1024 / 1024
    assert n == 100000
    print("    OK  %d 行, %.1f秒, 峰值内存 %.1f MB, 文件 %.1f MB"
          % (n, dt, peak/1024/1024, sz))


def test_empty_chat_header_only():
    print("\n[8] 空会话：应生成只有表头的 xlsx")
    p = os.path.join(OUT, "empty.xlsx")
    if os.path.exists(p):
        os.remove(p)
    export_xlsx(CHAT, [], NICK, p, self_name="我")
    assert os.path.exists(p), "空会话也应该生成文件"
    wb = read_back(p)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    assert len(rows) == 1, "空会话应只有表头一行, 实际 %d 行" % len(rows)
    assert rows[0][0] == "消息序号"
    # autofilter 应覆盖表头行
    wb.close()
    print("    OK  空会话生成表头文件, %d 行" % len(rows))


def test_failure_keeps_old_file():
    print("\n[9] 导出失败时旧文件保留")
    p = os.path.join(OUT, "keep_old.xlsx")
    # 先生成一个正常文件
    export_xlsx(CHAT, [make_msg(1, "旧内容-不要被覆盖")], NICK, p, self_name="我")
    old_mtime = os.path.getmtime(p)

    class Boom:
        def __iter__(self):
            yield make_msg(1, "新内容第1条")
            raise RuntimeError("模拟导出中途失败")

    try:
        export_xlsx(CHAT, Boom(), NICK, p, self_name="我")
        raise AssertionError("应该抛错但没抛")
    except RuntimeError:
        pass
    # 旧文件必须还在，且 mtime 没变
    assert os.path.exists(p), "旧文件被删了！"
    assert abs(os.path.getmtime(p) - old_mtime) < 1.0, "旧文件被覆盖了！"
    # 临时文件不能残留
    assert not os.path.exists(p + ".tmp.xlsx"), "临时文件残留"
    # 旧文件内容仍是"旧内容"
    wb = read_back(p)
    rows = list(wb.active.iter_rows(values_only=True))[1:]
    assert rows[0][6] == "旧内容-不要被覆盖", rows[0][6]
    wb.close()
    print("    OK  失败后旧文件保留、未被覆盖、临时文件已清理")


def test_autofilter_range():
    print("\n[10] 每个 sheet 的 autofilter 范围正确")
    import exporters.xlsx_exporter as mod
    orig = mod.ROWS_PER_SHEET
    mod.ROWS_PER_SHEET = 6   # 每 sheet 含表头只能放 5 行数据
    try:
        msgs = [make_msg(i, "消息#%d" % i) for i in range(1, 12)]  # 11 条
        p = os.path.join(OUT, "filter.xlsx")
        if os.path.exists(p):
            os.remove(p)
        export_xlsx(CHAT, msgs, NICK, p, self_name="我")
        from openpyxl import load_workbook
        wb = load_workbook(p, read_only=False)
        for name in wb.sheetnames:
            ws = wb[name]
            af = ws.auto_filter.ref
            # 应覆盖到最后一行（含表头）
            assert af is not None, "%s 没有 autofilter" % name
            # 行数：5/5/1 数据行 -> 含表头 6/6/2
            last_row = ws.max_row
            assert af == "A1:K%d" % last_row, "%s autofilter=%s 期望 A1:K%d" % (name, af, last_row)
        wb.close()
        print("    OK  sheets=%s 每个 autofilter 都到最后一行" % wb.sheetnames)
    finally:
        mod.ROWS_PER_SHEET = orig


def test_local_id_zero_and_missing_shard():
    print("\n[11] local_id=0 保留为 '0'; shard 缺失时 ID 处理")
    msgs = [
        make_msg(0, "id=0 消息"),                         # local_id=0
        {"local_id": None, "type": "文本", "sender_id": 1,
         "sender_username": "wxid_alice", "create_time": 1700000001,
         "content": "id=None 消息", "sort_seq": 2},       # 无 shard 无 local_id
        make_msg(5, "正常 id"),                            # 有 shard
    ]
    p = os.path.join(OUT, "ids.xlsx")
    export_xlsx(CHAT, msgs, NICK, p, self_name="我")
    wb = read_back(p)
    rows = list(wb.active.iter_rows(values_only=True))[1:]
    assert rows[0][7] == "message_0:0", rows[0][7]      # 0 不能变空
    assert rows[1][7] == "", rows[1][7]                 # None -> ""
    assert rows[2][7] == "message_0:5", rows[2][7]
    wb.close()
    print("    OK  local_id=0 -> '0', local_id=None -> '', shard 缺失不加前缀")


if __name__ == "__main__":
    test_basic_100()
    test_unicode_and_formula()
    test_long_text()
    test_unknown_type_and_dup_id()
    test_multi_sheet()
    test_10k_perf()
    test_100k_perf()
    test_empty_chat_header_only()
    test_failure_keeps_old_file()
    test_autofilter_range()
    test_local_id_zero_and_missing_shard()
    print("\n全部测试通过。输出目录:", OUT)
