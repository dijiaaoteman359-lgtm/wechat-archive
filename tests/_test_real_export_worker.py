# -*- coding: utf-8 -*-
"""真实导出 Worker 分支测试（使用内存 FakeDB，不连接真实微信库）。"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QCoreApplication
from gui.data_source.real import WeChatChatDataSource, WeChatDataSourceFactory
from gui.workers.export_worker import ExportWorker

APP = QCoreApplication.instance() or QCoreApplication([])


class FakeDB:
    def __init__(self, messages=None):
        self.wxid = "wxid_self"
        self.account_dir = tempfile.gettempdir()
        self._db_files = []
        self.closed = False
        self._messages = list(messages or [])

    def get_self_info(self):
        return {"nick_name": "我"}

    def get_messages(self, user, limit=20, offset=0):
        if user != "wxid_a":
            return []
        return self._messages[offset: offset + limit]

    def get_message_row(self, *args, **kwargs):
        return None

    def close(self):
        self.closed = True


class FakeFactory(WeChatDataSourceFactory):
    def __init__(self, messages):
        super().__init__()
        self._messages = messages
        self.instances = []

    def create(self):
        ds = WeChatChatDataSource(FakeDB(self._messages))
        self.instances.append(ds)
        return ds


def msg(local_id, ts, text, sender_id=1):
    return {
        "local_id": local_id,
        "create_time": ts,
        "sender_id": sender_id,
        "sender_username": "wxid_peer" if sender_id != 2 else "",
        "type": "文本",
        "content": text,
        "shard": "",
    }


def run(worker):
    events = {"ok": [], "failed": [], "cancelled": [], "logs": []}
    worker.finished_ok.connect(lambda s: events["ok"].append(s))
    worker.failed.connect(lambda e: events["failed"].append(e))
    worker.cancelled.connect(lambda: events["cancelled"].append(True))
    worker.log.connect(lambda s: events["logs"].append(s))
    worker.run()
    return events


def main():
    passed = 0
    failed = 0
    tmp_root = tempfile.mkdtemp(prefix="e5_real_worker_")

    def check(name, cond):
        nonlocal passed, failed
        if cond:
            print("  OK  " + name)
            passed += 1
        else:
            print("  FAIL " + name)
            failed += 1

    # 三个消息按 DESC 返回，Worker 应转为 ASC；日期范围可过滤
    msgs = [
        msg(3, 1710000000, "第三条"),
        msg(2, 1708000000, "第二条"),
        msg(1, 1706000000, "第一条", sender_id=2),
    ]
    f = FakeFactory(msgs)
    out = os.path.join(tmp_root, "all_formats")
    os.makedirs(out, exist_ok=True)
    w = ExportWorker(
        [{"username": "wxid_a", "name": "甲", "message_count": 3},
         {"username": "wxid_b", "name": "乙", "message_count": 0}],
        ["html", "txt", "csv", "json", "xlsx"], out,
        data_source_factory=f, date_start="2024-01-01", date_end="2024-12-31")
    ev = run(w)
    check("全格式完成信号", len(ev["ok"]) == 1 and not ev["failed"] and not ev["cancelled"])
    if ev["ok"]:
        r = ev["ok"][0]
        check("全格式 done 计数", r["done"] == 1 and r["skipped"] == 1 and r["messages"] == 3)
        check("正式目录存在", os.path.isdir(r["out_dir"]))
        check("partial 已移除", not os.path.exists(r["out_dir"] + ".partial"))
        check("HTML 文件", len(os.listdir(os.path.join(r["out_dir"], "HTML"))) == 1)
        check("TXT 文件", len(os.listdir(os.path.join(r["out_dir"], "TXT"))) == 1)
        check("CSV 文件", len(os.listdir(os.path.join(r["out_dir"], "CSV"))) == 1)
        check("JSON 文件", len(os.listdir(os.path.join(r["out_dir"], "JSON"))) == 1)
        check("XLSX 文件", len(os.listdir(os.path.join(r["out_dir"], "XLSX"))) == 1)
        check("index.html", os.path.isfile(os.path.join(r["out_dir"], "index.html")))
    check("数据源已关闭", f.instances and f.instances[0].closed)

    # 仅 TXT：历史 bug 是 done 始终为 0，本项固定回归
    f2 = FakeFactory(msgs)
    out2 = os.path.join(tmp_root, "txt_only")
    os.makedirs(out2, exist_ok=True)
    w2 = ExportWorker(
        [{"username": "wxid_a", "name": "甲", "message_count": 3}],
        ["txt"], out2, data_source_factory=f2,
        date_start="2024-01-01", date_end="2024-12-31")
    ev2 = run(w2)
    check("TXT 完成信号", len(ev2["ok"]) == 1 and not ev2["failed"])
    if ev2["ok"]:
        check("TXT done=1", ev2["ok"][0]["done"] == 1)
        check("TXT 无 index", not os.path.isfile(os.path.join(ev2["ok"][0]["out_dir"], "index.html")))
        check("TXT 无媒体目录", not os.path.isdir(os.path.join(ev2["ok"][0]["out_dir"], "媒体")))
    check("TXT 数据源已关闭", f2.instances and f2.instances[0].closed)

    # 日期范围过滤：2024-02-01 至 2024-02-15 仅保留第二条
    f3 = FakeFactory(msgs)
    out3 = os.path.join(tmp_root, "range")
    os.makedirs(out3, exist_ok=True)
    w3 = ExportWorker(
        [{"username": "wxid_a", "name": "甲", "message_count": 3}],
        ["txt"], out3, data_source_factory=f3,
        date_start="2024-02-01", date_end="2024-02-15")
    ev3 = run(w3)
    check("日期范围完成", len(ev3["ok"]) == 1 and ev3["ok"][0]["done"] == 1)
    check("日期范围消息数", len(ev3["ok"]) > 0 and ev3["ok"][0]["messages"] == 1)
    check("日期范围数据源关闭", f3.instances and f3.instances[0].closed)

    # 取消：在账号连接日志后立刻置位，应保留 .partial、不发出 ok
    f4 = FakeFactory(msgs)
    out4 = os.path.join(tmp_root, "cancel")
    os.makedirs(out4, exist_ok=True)
    w4 = ExportWorker(
        [{"username": "wxid_a", "name": "甲", "message_count": 3}],
        ["txt"], out4, data_source_factory=f4,
        date_start="2024-01-01", date_end="2024-12-31")
    ev4 = {"ok": [], "failed": [], "cancelled": []}
    w4.finished_ok.connect(lambda s: ev4["ok"].append(s))
    w4.failed.connect(lambda e: ev4["failed"].append(e))
    w4.cancelled.connect(lambda: ev4["cancelled"].append(True))
    w4.log.connect(lambda s: w4.cancel() if "账号已连接" in s else None)
    w4.run()
    check("取消信号", bool(ev4["cancelled"]) and not ev4["ok"] and not ev4["failed"])
    partials = [p for p in os.listdir(out4) if p.endswith(".partial")]
    check("取消保留 partial", len(partials) == 1)
    check("取消数据源关闭", f4.instances and f4.instances[0].closed)

    # 输出目录不存在：失败，不创建 partial
    f5 = FakeFactory(msgs)
    out5 = os.path.join(tmp_root, "missing", "nested")
    w5 = ExportWorker(
        [{"username": "wxid_a", "name": "甲", "message_count": 3}],
        ["txt"], out5, data_source_factory=f5)
    ev5 = run(w5)
    check("输出目录不存在失败", len(ev5["failed"]) == 1 and not ev5["ok"])
    check("输出目录不存在无产物", not os.path.isdir(out5))

    # 无可用格式：失败
    f6 = FakeFactory(msgs)
    out6 = os.path.join(tmp_root, "bad_fmt")
    os.makedirs(out6, exist_ok=True)
    w6 = ExportWorker(
        [{"username": "wxid_a", "name": "甲", "message_count": 3}],
        ["unknown"], out6, data_source_factory=f6)
    ev6 = run(w6)
    check("无可用格式失败", len(ev6["failed"]) == 1 and "格式" in ev6["failed"][0])

    # 同一秒内连续创建目录应唯一
    d7 = os.path.join(tmp_root, "unique")
    os.makedirs(d7, exist_ok=True)
    n1, p1 = ExportWorker._create_run_dir(d7)
    n2, p2 = ExportWorker._create_run_dir(d7)
    check("唯一目录名", n1 != n2 and os.path.basename(p1) != os.path.basename(p2))

    shutil.rmtree(tmp_root, ignore_errors=True)
    print("\n结果: %d passed, %d failed" % (passed, failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
