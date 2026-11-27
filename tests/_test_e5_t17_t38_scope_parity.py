# -*- coding: utf-8 -*-
"""E5 T17/T38：Loader 与 SearchWorker(chats=None) 数据范围一致性。

目标：
- T17：Loader 与全部搜索使用同一规范化规则，有效 username 集合一致；
- T38：SearchWorker 的 chats=None 走普通列表，实际遍历的 username 集合与 Loader 一致。

真实组件：ChatListLoader、SearchWorker(QThread)、FakeChatDataSource；
不使用 Mock/FakeThread，不替换 QThread 状态方法，不连接真实微信数据库。
"""
import os
import sys
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("GUI_TEST_MODE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

from gui.data_source.fake import FakeChatDataSource
from gui.workers.chat_list_loader import ChatListLoader
from gui.workers.search_worker import SearchWorker


RAW_CHATS = [
    {"username": " u1 ", "name": "张三", "message_count": 3, "md5": "a"},
    {"username": "u2", "name": None, "message_count": 2},
    None,
    {"username": "  ", "name": "x"},
    {"username": 123, "name": "x"},
    {"username": "u1", "name": "李四", "message_count": 5},
    {"username": "u3", "name": 42, "message_count": 1},
    {"username": "u4", "name": "   ", "message_count": 0},
    {"username": "u5", "message_count": True},
    {"username": "u6", "message_count": -2},
    {"username": "u7", "message_count": "5"},
    {"username": "u8"},
    {"username": "u2", "name": 5, "message_count": -1},
]

EXPECTED_USERS = {"u1", "u2", "u3", "u4", "u5", "u6", "u7", "u8"}


def messages():
    ts = 1700000000
    data = {}
    for idx in range(1, 8):
        data["u%d" % idx] = [{
            "sender_username": "tester",
            "create_time": ts + idx,
            "content": "hit message %d" % idx,
            "type": "text",
            "local_id": idx,
            "shard": "msg_0.db",
        }]
    data["u8"] = []
    return data


class RecordingSource:
    def __init__(self, source, label):
        self.source = source
        self.label = label
        self.lock = threading.Lock()
        self.get_users = []
        self.get_threads = []
        self.list_calls = 0
        self.diag_calls = 0
        self.list_threads = []
        self.diag_threads = []

    def list_message_chats(self):
        with self.lock:
            self.list_calls += 1
            self.list_threads.append(threading.get_ident())
        return self.source.list_message_chats()

    def list_message_chats_with_diagnostics(self):
        with self.lock:
            self.diag_calls += 1
            self.diag_threads.append(threading.get_ident())
        return self.source.list_message_chats_with_diagnostics()

    def get_messages(self, user, limit=20, offset=0):
        with self.lock:
            self.get_users.append(user)
            self.get_threads.append(threading.get_ident())
        return self.source.get_messages(user, limit=limit, offset=offset)


class SingleFactory:
    def __init__(self, source):
        self.source = source
        self.create_calls = 0
        self.create_threads = []

    def create(self):
        self.create_calls += 1
        self.create_threads.append(threading.get_ident())
        return self.source


passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  OK  %s" % name)
    else:
        failed += 1
        print("  FAIL %s  %s" % (name, detail))


def process_events():
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def wait_thread(thread, label, timeout_ms=5000):
    ok = thread.wait(timeout_ms)
    process_events()
    print("  [WAIT] %s wait_return=%s isFinished=%s isRunning=%s"
          % (label, ok, thread.isFinished(), thread.isRunning()))
    return ok


def run_loader():
    source = RecordingSource(
        FakeChatDataSource(RAW_CHATS, messages()), "loader")
    factory = SingleFactory(source)
    loader = ChatListLoader(factory)
    events = {"ready": None, "failed": None, "finished": 0}
    loader.chats_ready.connect(
        lambda chats, diagnostics: events.update(ready=(chats, diagnostics)))
    loader.load_failed.connect(lambda err: events.update(failed=err))
    loader.finished.connect(lambda: events.update(finished=events["finished"] + 1))
    loader.start()
    wait_thread(loader, "T17_loader")
    process_events()
    chats, diagnostics = events["ready"] if events["ready"] else (None, None)
    users = {c.get("username") for c in (chats or [])}
    return source, factory, loader, events, users, diagnostics


def run_worker():
    source = RecordingSource(
        FakeChatDataSource(RAW_CHATS, messages()), "worker")
    factory = SingleFactory(source)
    worker = SearchWorker("hit", None, data_source_factory=factory)
    events = {"ok": None, "failed": None, "cancelled": 0, "finished": 0,
              "results": None}
    worker.finished_ok.connect(lambda stats: events.update(ok=stats))
    worker.result_ready.connect(lambda results: events.update(results=results))
    worker.failed.connect(lambda err: events.update(failed=err))
    worker.cancelled.connect(lambda: events.update(cancelled=events["cancelled"] + 1))
    worker.finished.connect(lambda: events.update(finished=events["finished"] + 1))
    worker.start()
    wait_thread(worker, "T38_worker")
    process_events()
    return source, factory, worker, events


def main():
    print("E5-T17/T38 Loader 与 SearchWorker(chats=None) 数据范围一致性")
    print("QT_QPA_PLATFORM=%s GUI_TEST_MODE=%s"
          % (os.environ.get("QT_QPA_PLATFORM"), os.environ.get("GUI_TEST_MODE")))
    app = QApplication.instance() or QApplication([])
    loader = None
    worker = None
    try:
        loader_source, loader_factory, loader, loader_events, loader_users, diagnostics = run_loader()
        check("T17 Loader 有界退出", loader.isFinished() and not loader.isRunning())
        check("T17 Loader create 恰一次", loader_factory.create_calls == 1)
        check("T17 Loader chats_ready 恰一次", loader_events["ready"] is not None)
        check("T17 Loader 无 load_failed", loader_events["failed"] is None)
        check("T17 Loader 用户集合符合预期",
              loader_users == EXPECTED_USERS, "loader_users=%r" % loader_users)
        check("T17 Loader 使用诊断接口",
              loader_source.diag_calls == 1 and loader_source.list_calls == 0,
              "diag=%s plain=%s" % (loader_source.diag_calls, loader_source.list_calls))
        check("T17 Loader 诊断统计为 11",
              diagnostics and diagnostics.get("adapter")
              and getattr(diagnostics["adapter"], "total", None) == 11,
              "diagnostics=%r" % (diagnostics,))

        worker_source, worker_factory, worker, worker_events = run_worker()
        check("T38 Worker 有界退出", worker.isFinished() and not worker.isRunning())
        check("T38 Worker create 恰一次", worker_factory.create_calls == 1)
        check("T38 Worker 成功信号恰一次", worker_events["ok"] is not None)
        check("T38 Worker 无 failed/cancelled",
              worker_events["failed"] is None and worker_events["cancelled"] == 0)
        check("T38 Worker 普通列表恰一次",
              worker_source.list_calls == 1 and worker_source.diag_calls == 0,
              "plain=%s diag=%s" % (worker_source.list_calls, worker_source.diag_calls))
        check("T38 Worker 遍历用户集合与 Loader 相等",
              set(worker_source.get_users) == loader_users,
              "worker=%r loader=%r" % (set(worker_source.get_users), loader_users))
        check("T38 Worker 恰好遍历 8 个会话",
              len(worker_source.get_users) == 8
              and len(set(worker_source.get_users)) == 8,
              "get_users=%r" % worker_source.get_users)
        check("T38 Worker 扫描/命中 7/7",
              worker_events["ok"]
              and worker_events["ok"].get("matched") == 7
              and worker_events["ok"].get("scanned") == 7,
              "stats=%r" % (worker_events["ok"],))
        check("T38 Worker 结果 username 字段完整",
              isinstance(worker_events["results"], list)
              and all(isinstance(item, dict) and item.get("username") in EXPECTED_USERS
                      for item in worker_events["results"]),
              "results=%r" % (worker_events["results"],))
        check("T38 Worker 与 Loader 规范化集合相同",
              loader_users == EXPECTED_USERS and set(worker_source.get_users) == EXPECTED_USERS)
        check("T17/T38 不在主线程 create/读取数据源",
              all(tid != threading.get_ident() for tid in
                  loader_source.list_threads + loader_source.diag_threads
                  + loader_source.get_threads
                  + worker_source.list_threads + worker_source.diag_threads
                  + worker_source.get_threads
                  + loader_factory.create_threads + worker_factory.create_threads))
    finally:
        if loader is not None:
            if not loader.isFinished():
                loader.wait(3000)
            loader.deleteLater()
        if worker is not None:
            if not worker.isFinished():
                worker.wait(3000)
            worker.deleteLater()
        process_events()

    print("\nSUMMARY: %d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
