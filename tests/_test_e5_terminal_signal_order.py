# -*- coding: utf-8 -*-
"""E5-T89：业务终态信号与 QThread.finished 顺序专项补测。

目标：
- 分别在真实 ChatListLoader / SearchWorker 上验证成功、失败、取消路径；
- 记录业务终态信号（chats_ready/load_failed/finished_ok/failed/cancelled）
  与 QThread.finished 的发射顺序；
- 证明 finally 内数据源 close 发生在业务终态信号之前；
- 证明 QThread.finished 在 run() 返回之后；
- 区分 direct（发射线程同步记录）与 queued（主线程事件循环接收）顺序；
- 不使用 Mock/FakeThread、不替换 isRunning()/isFinished()/wait()、不 terminate()。

边界：
- 数据源全部为测试 Fake；
- 不连接真实 WeChatDB；
- 不覆盖 SearchPage 的 UI 细节（另由 E5-GAP-04/E3/E4/GAP-03 证据记录）；
- Loader 取消按生产契约不发 chats_ready/load_failed，只发 QThread.finished。
"""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"

import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QEventLoop, QThread, Qt
from PySide6.QtWidgets import QApplication

from gui.workers.chat_list_loader import ChatListLoader
from gui.workers.search_worker import SearchWorker
from gui.pages.search_page import (
    SearchPage, READY, SEARCH_DONE, SEARCH_FAILED, CANCELLED,
)

app = QApplication.instance() or QApplication([])

passed = failed = skipped = 0
keep_alive = []


def fail(name, detail=""):
    global failed
    failed += 1
    print("  FAIL %s%s" % (name, ("  " + detail) if detail else ""))


def ok(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  OK  %s" % name)
        return True
    failed += 1
    print("  FAIL %s%s" % (name, ("  " + detail) if detail else ""))
    return False


def pump_events(rounds=8):
    for _ in range(rounds):
        app.processEvents(QEventLoop.AllEvents, 20)


def pump_for(ms):
    deadline = time.monotonic() + ms / 1000.0
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.AllEvents, 20)


def wait_thread(thread, timeout_ms=5000, label="thread"):
    """真实 QThread.wait；有界等待后再检查 finished/running。"""
    wait_ok = False
    try:
        wait_ok = bool(thread.wait(timeout_ms))
    except RuntimeError as exc:
        fail("%s wait RuntimeError" % label, "%s: %s" % (type(exc).__name__, exc))
        return False
    pump_for(300)
    try:
        finished = bool(thread.isFinished())
        running = bool(thread.isRunning())
    except RuntimeError as exc:
        fail("%s state RuntimeError" % label, "%s: %s" % (type(exc).__name__, exc))
        return False
    print("  [WAIT] %s wait_return=%r isFinished=%r isRunning=%r"
          % (label, wait_ok, finished, running))
    return wait_ok and finished and not running


class ObservedLoader(ChatListLoader):
    def __init__(self, factory, parent=None):
        super().__init__(factory, parent=parent)
        self.run_exited = False

    def run(self):
        try:
            super().run()
        finally:
            self.run_exited = True


class ObservedWorker(SearchWorker):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.run_exited = False

    def run(self):
        try:
            super().run()
        finally:
            self.run_exited = True


class DataSource:
    """测试 Fake；支持成功、失败、取消阻塞三种模式。"""

    def __init__(self, chats, messages=None, block_list=False,
                 block_get=False, raise_list=False, raise_get=False,
                 block_close=False):
        self.chats = list(chats)
        self.messages = list(messages or [])
        self.block_list = block_list
        self.block_get = block_get
        self.raise_list = raise_list
        self.raise_get = raise_get
        self.block_close = block_close
        self.list_entered = threading.Event()
        self.get_entered = threading.Event()
        self.release = threading.Event()
        self.close_entered = threading.Event()
        self.close_release = threading.Event()
        self.list_calls = 0
        self.get_calls = 0
        self.close_calls = 0
        self.list_thread_id = None
        self.get_thread_id = None
        self.close_thread_id = None
        self.closed = False

    def list_message_chats(self):
        self.list_calls += 1
        self.list_thread_id = threading.get_ident()
        self.list_entered.set()
        if self.block_list:
            if not self.release.wait(15.0):
                raise RuntimeError("controlled list release timeout")
        if self.raise_list:
            raise RuntimeError("controlled list failure")
        return list(self.chats)

    def get_messages(self, user, limit=1000, offset=0):
        self.get_calls += 1
        self.get_thread_id = threading.get_ident()
        self.get_entered.set()
        if self.block_get:
            if not self.release.wait(15.0):
                raise RuntimeError("controlled get release timeout")
        if self.raise_get:
            raise RuntimeError("controlled get failure")
        return list(self.messages)

    def close(self):
        self.close_calls += 1
        self.close_thread_id = threading.get_ident()
        self.close_entered.set()
        if self.block_close:
            if not self.close_release.wait(15.0):
                raise RuntimeError("controlled close release timeout")
        self.closed = True


class Factory:
    def __init__(self, ds):
        self.ds = ds
        self.create_calls = 0
        self.instances = []

    def create(self):
        self.create_calls += 1
        self.instances.append(self.ds)
        return self.ds


class PageFactory:
    """首次 create 供页面初始 Loader，第二次 create 供 SearchWorker。"""

    def __init__(self, loader_ds, worker_ds):
        self.loader_ds = loader_ds
        self.worker_ds = worker_ds
        self.create_calls = 0
        self.instances = []

    def create(self):
        idx = self.create_calls
        self.create_calls += 1
        if idx == 0:
            ds = self.loader_ds
        elif idx == 1:
            ds = self.worker_ds
        else:
            raise RuntimeError("unexpected page create() call index %d" % idx)
        self.instances.append(ds)
        return ds


class SignalLog:
    """同时记录发射线程的 direct 事件与主线程的 queued 接收事件。"""

    def __init__(self, factory, label):
        self.factory = factory
        self.label = label
        self.lock = threading.RLock()
        self.direct = []
        self.queued = []

    def _snapshot(self, thread):
        ds = self.factory.instances[-1] if self.factory.instances else None
        return {
            "label": self.label,
            "thread_name": QThread.currentThread().objectName(),
            "thread_id": threading.get_ident(),
            "run_exited": bool(getattr(thread, "run_exited", False)),
            "close_calls": ds.close_calls if ds is not None else None,
            "closed": ds.closed if ds is not None else None,
            "close_thread_id": ds.close_thread_id if ds is not None else None,
        }

    def _direct(self, thread, name, args):
        event = self._snapshot(thread)
        event.update({"name": name, "args": args, "kind": "direct"})
        with self.lock:
            self.direct.append(event)

    def _queued(self, thread, name, args):
        event = self._snapshot(thread)
        event.update({"name": name, "args": args, "kind": "queued"})
        with self.lock:
            self.queued.append(event)

    def attach(self, thread, names):
        for name in names:
            sig = getattr(thread, name)
            sig.connect(lambda *args, n=name: self._direct(thread, n, args),
                        Qt.DirectConnection)
            sig.connect(lambda *args, n=name: self._queued(thread, n, args),
                        Qt.QueuedConnection)


def first_index(events, name):
    for index, event in enumerate(events):
        if event["name"] == name:
            return index
    return -1


def count_name(events, name):
    return sum(1 for event in events if event["name"] == name)


def print_events(label, events):
    print("  [EVENTS] %s" % label)
    for index, event in enumerate(events):
        print("    %02d %s %-14s thread=%s run_exited=%r closed=%r close_calls=%r args=%r"
              % (index, event["kind"], event["name"], event["thread_name"],
                 event["run_exited"], event["closed"], event["close_calls"],
                 event["args"]))


def assert_order(log, business_name, label, require_run_exited=True):
    direct = log.direct
    queued = log.queued
    i = first_index(direct, business_name)
    j = first_index(direct, "finished")
    qi = first_index(queued, business_name)
    qj = first_index(queued, "finished")
    ok("%s direct %s 在 finished 之前" % (label, business_name), i >= 0 and j >= 0 and i < j,
       "direct=%r" % direct)
    ok("%s queued %s 在 finished 之前" % (label, business_name), qi >= 0 and qj >= 0 and qi < qj,
       "queued=%r" % queued)

    business = direct[i] if i >= 0 else None
    finish = direct[j] if j >= 0 else None
    if business:
        if require_run_exited:
            ok("%s 业务信号时 run_exited=False" % label, business["run_exited"] is False)
        ok("%s 业务信号前数据源已 close" % label,
           business["closed"] is True and business["close_calls"] == 1)
        ok("%s 业务信号与 close 同在线程内" % label,
           business["close_thread_id"] == business["thread_id"])
    if finish:
        if require_run_exited:
            ok("%s finished 时 run_exited=True" % label, finish["run_exited"] is True)
        ok("%s finished 时数据源仍只 close 一次" % label,
           finish["closed"] is True and finish["close_calls"] == 1)


def no_business_signal(log, label):
    names = ["chats_ready", "load_failed", "finished_ok", "failed", "cancelled"]
    for name in names:
        ok("%s 不发送 %s" % (label, name), count_name(log.direct, name) == 0
           and count_name(log.queued, name) == 0)


def run_loader_case(label, ds, cancel_after_enter=False):
    factory = Factory(ds)
    loader = ObservedLoader(factory)
    loader.setObjectName("E5_T89_" + label + "_LOADER")
    log = SignalLog(factory, label)
    log.attach(loader, ["chats_ready", "load_failed", "finished"])
    loader.start()
    if cancel_after_enter:
        ok("%s 数据源已进入 list_message_chats" % label, ds.list_entered.wait(2.0))
        loader.cancel()
        ds.release.set()
    finished_ok = wait_thread(loader, 5000, label + "_loader")
    ok("%s Loader 线程有界退出" % label, finished_ok)
    print_events(label, log.direct)
    print_events(label + "_queued", log.queued)
    return loader, ds, log


def run_worker_case(label, ds):
    factory = Factory(ds)
    worker = ObservedWorker("needle", None if ds.raise_list else [{"username": "chat_t89", "name": "T89会话"}],
                            data_source_factory=factory)
    worker.setObjectName("E5_T89_" + label + "_WORKER")
    log = SignalLog(factory, label)
    log.attach(worker, ["finished_ok", "failed", "cancelled", "finished"])
    worker.start()
    if ds.block_get:
        ok("%s 数据源已进入 get_messages" % label, ds.get_entered.wait(2.0))
        worker.cancel()
        ds.release.set()
    finished_ok = wait_thread(worker, 5000, label + "_worker")
    ok("%s Worker 线程有界退出" % label, finished_ok)
    print_events(label, log.direct)
    print_events(label + "_queued", log.queued)
    return worker, ds, log


def test_loader_success():
    print("\n[L1] Loader 成功：chats_ready → close → QThread.finished")
    ds = DataSource([{"username": "chat_ok", "name": "成功会话", "message_count": 1}])
    loader, ds, log = run_loader_case("L1", ds)
    assert_order(log, "chats_ready", "L1")
    ok("L1 成功业务信号恰一次", count_name(log.direct, "chats_ready") == 1)
    ok("L1 失败信号为 0", count_name(log.direct, "load_failed") == 0)
    ok("L1 QThread.finished 恰一次", count_name(log.direct, "finished") == 1)
    ok("L1 数据源 close 恰一次", ds.close_calls == 1)
    ok("L1 数据源在 Loader 线程创建", ds.list_thread_id == ds.close_thread_id)


def test_loader_failure():
    print("\n[L2] Loader 失败：load_failed → close → QThread.finished")
    ds = DataSource([], raise_list=True)
    loader, ds, log = run_loader_case("L2", ds)
    assert_order(log, "load_failed", "L2")
    ok("L2 失败业务信号恰一次", count_name(log.direct, "load_failed") == 1)
    ok("L2 成功信号为 0", count_name(log.direct, "chats_ready") == 0)
    ok("L2 QThread.finished 恰一次", count_name(log.direct, "finished") == 1)
    ok("L2 数据源 close 恰一次", ds.close_calls == 1)


def test_loader_cancel():
    print("\n[L3] Loader 取消：无业务终态信号，仅 QThread.finished")
    ds = DataSource([{"username": "chat_cancel", "name": "取消会话", "message_count": 0}],
                    block_list=True)
    loader, ds, log = run_loader_case("L3", ds, cancel_after_enter=True)
    no_business_signal(log, "L3")
    ok("L3 QThread.finished 恰一次", count_name(log.direct, "finished") == 1)
    ok("L3 数据源 close 恰一次", ds.close_calls == 1)
    finish = log.direct[first_index(log.direct, "finished")]
    ok("L3 finished 时 run_exited=True", finish["run_exited"] is True)


def test_worker_success():
    print("\n[W1] Worker 成功：finished_ok → close → QThread.finished")
    ds = DataSource(
        [{"username": "chat_w1", "name": "Worker成功"}],
        messages=[{"sender_username": "s", "create_time": 1700000000,
                   "content": "needle in content", "type": "text", "local_id": 1}])
    worker, ds, log = run_worker_case("W1", ds)
    assert_order(log, "finished_ok", "W1")
    ok("W1 成功业务信号恰一次", count_name(log.direct, "finished_ok") == 1)
    ok("W1 失败/取消信号为 0",
       count_name(log.direct, "failed") == 0 and count_name(log.direct, "cancelled") == 0)
    ok("W1 QThread.finished 恰一次", count_name(log.direct, "finished") == 1)
    ok("W1 数据源 close 恰一次", ds.close_calls == 1)


def test_worker_failure():
    print("\n[W2] Worker 失败：failed → close → QThread.finished")
    ds = DataSource([], raise_list=True)
    worker, ds, log = run_worker_case("W2", ds)
    assert_order(log, "failed", "W2")
    ok("W2 失败业务信号恰一次", count_name(log.direct, "failed") == 1)
    ok("W2 成功/取消信号为 0",
       count_name(log.direct, "finished_ok") == 0 and count_name(log.direct, "cancelled") == 0)
    ok("W2 QThread.finished 恰一次", count_name(log.direct, "finished") == 1)
    ok("W2 数据源 close 恰一次", ds.close_calls == 1)


def test_worker_cancel():
    print("\n[W3] Worker 取消：cancelled → close → QThread.finished")
    ds = DataSource(
        [{"username": "chat_w3", "name": "Worker取消"}],
        messages=[{"sender_username": "s", "create_time": 1700000000,
                   "content": "needle", "type": "text", "local_id": 2}],
        block_get=True)
    worker, ds, log = run_worker_case("W3", ds)
    assert_order(log, "cancelled", "W3")
    ok("W3 取消业务信号恰一次", count_name(log.direct, "cancelled") == 1)
    ok("W3 成功/失败信号为 0",
       count_name(log.direct, "finished_ok") == 0 and count_name(log.direct, "failed") == 0)
    ok("W3 QThread.finished 恰一次", count_name(log.direct, "finished") == 1)
    ok("W3 数据源 close 恰一次", ds.close_calls == 1)


def wait_page_idle(page, timeout_ms=4000):
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.AllEvents, 20)
        if page._loader is None and page._worker is None and page.is_background_idle():
            return True
    app.processEvents(QEventLoop.AllEvents, 20)
    return page._loader is None and page._worker is None and page.is_background_idle()


def make_page(loader_ds, worker_ds):
    factory = PageFactory(loader_ds, worker_ds)
    page = SearchPage(data_source_factory=factory)
    ready_ok = wait_page_idle(page, 3000)
    ok("页面初始 Loader 完成且 idle", ready_ok)
    ok("页面初始状态 READY", page._state == READY, "state=%r" % page._state)
    return page, factory


def release_page_thread(page, worker, ds, label):
    if ds is not None and ds.close_entered.is_set():
        ds.close_release.set()
    idle_ok = wait_page_idle(page, 4000)
    ok("%s 页面最终 idle" % label, idle_ok)


def test_page_worker_success():
    print("\n[P1] SearchPage Worker 成功：cleanup 期间拒绝新任务，finished_ok 先于 finished")
    loader_ds = DataSource([{"username": "page_chat", "name": "页面会话", "message_count": 1}])
    worker_ds = DataSource(
        [{"username": "page_chat", "name": "页面会话", "message_count": 1}],
        messages=[{"sender_username": "s", "create_time": 1700000000,
                   "content": "needle page", "type": "text", "local_id": 3}],
        block_get=True, block_close=True)
    page, factory = make_page(loader_ds, worker_ds)
    page.kw_edit.setText("needle")
    page.chat_combo.setCurrentIndex(0)
    try:
        page._start()
        worker = page._worker
        ok("P1 页面创建真实 Worker", isinstance(worker, SearchWorker) and worker is not None)
        log = SignalLog(factory, "P1")
        log.attach(worker, ["finished_ok", "failed", "cancelled", "finished"])
        ok("P1 Worker 数据源已进入 get_messages", worker_ds.get_entered.wait(2.0))
        worker_ds.release.set()
        ok("P1 Worker 数据源进入 close 清理", worker_ds.close_entered.wait(2.0))
        ok("P1 close 清理期间页面非 idle", not page.is_background_idle())
        ok("P1 close 清理期间 cleanup_pending=True", page._cleanup_pending is True)
        old_worker = page._worker
        page._start()
        ok("P1 close 清理期间不启动第二个 Worker", page._worker is old_worker)
        worker_ds.close_release.set()
        release_page_thread(page, worker, worker_ds, "P1")
        assert_order(log, "finished_ok", "P1", require_run_exited=False)
        ok("P1 最终页面 SEARCH_DONE", page._state == SEARCH_DONE, "state=%r" % page._state)
        ok("P1 最终页面按钮为完成态",
           page.search_btn.isEnabled() and not page.cancel_btn.isEnabled())
        ok("P1 数据源 close 恰一次", worker_ds.close_calls == 1)
        ok("P1 页面引用清理", page._worker is None and page._worker_meta is None)
    finally:
        worker_ds.close_release.set()
        worker_ds.release.set()
        if page._worker is not None:
            page._worker.wait(3000)
        pump_for(200)
        page.deleteLater()
        pump_for(200)


def test_page_worker_failure():
    print("\n[P2] SearchPage Worker 失败：failed 先于 finished，页面 SEARCH_FAILED")
    loader_ds = DataSource([{"username": "page_chat", "name": "页面会话", "message_count": 1}])
    worker_ds = DataSource([], block_list=True, raise_list=True)
    page, factory = make_page(loader_ds, worker_ds)
    page.kw_edit.setText("needle")
    page.chat_combo.setCurrentIndex(0)
    try:
        page._start()
        worker = page._worker
        log = SignalLog(factory, "P2")
        log.attach(worker, ["finished_ok", "failed", "cancelled", "finished"])
        ok("P2 Worker 数据源已进入 list_message_chats", worker_ds.list_entered.wait(2.0))
        worker_ds.release.set()
        release_page_thread(page, worker, worker_ds, "P2")
        assert_order(log, "failed", "P2", require_run_exited=False)
        ok("P2 最终页面 SEARCH_FAILED", page._state == SEARCH_FAILED, "state=%r" % page._state)
        ok("P2 最终页面按钮为失败态",
           page.search_btn.isEnabled() and not page.cancel_btn.isEnabled())
        ok("P2 数据源 close 恰一次", worker_ds.close_calls == 1)
        ok("P2 页面引用清理", page._worker is None and page._worker_meta is None)
    finally:
        worker_ds.release.set()
        if page._worker is not None:
            page._worker.wait(3000)
        pump_for(200)
        page.deleteLater()
        pump_for(200)


def test_page_worker_cancel():
    print("\n[P3] SearchPage Worker 取消：cancelled 先于 finished，页面 CANCELLED")
    loader_ds = DataSource([{"username": "page_chat", "name": "页面会话", "message_count": 1}])
    worker_ds = DataSource(
        [{"username": "page_chat", "name": "页面会话", "message_count": 1}],
        messages=[{"sender_username": "s", "create_time": 1700000000,
                   "content": "needle page", "type": "text", "local_id": 4}],
        block_get=True)
    page, factory = make_page(loader_ds, worker_ds)
    page.kw_edit.setText("needle")
    page.chat_combo.setCurrentIndex(1)
    try:
        page._start()
        worker = page._worker
        log = SignalLog(factory, "P3")
        log.attach(worker, ["finished_ok", "failed", "cancelled", "finished"])
        ok("P3 Worker 数据源已进入 get_messages", worker_ds.get_entered.wait(2.0))
        page._cancel()
        worker_ds.release.set()
        release_page_thread(page, worker, worker_ds, "P3")
        assert_order(log, "cancelled", "P3", require_run_exited=False)
        ok("P3 最终页面 CANCELLED", page._state == CANCELLED, "state=%r" % page._state)
        ok("P3 最终页面按钮为取消态",
           page.search_btn.isEnabled() and not page.cancel_btn.isEnabled())
        ok("P3 数据源 close 恰一次", worker_ds.close_calls == 1)
        ok("P3 页面引用清理", page._worker is None and page._worker_meta is None)
    finally:
        worker_ds.release.set()
        if page._worker is not None:
            page._worker.wait(3000)
        pump_for(200)
        page.deleteLater()
        pump_for(200)


def main():
    print("E5-T89 业务终态信号与 QThread.finished 顺序专项补测")
    print("QT_QPA_PLATFORM=%s GUI_TEST_MODE=%s" % (
        os.environ.get("QT_QPA_PLATFORM"), os.environ.get("GUI_TEST_MODE")))
    tests = [
        ("L1", test_loader_success),
        ("L2", test_loader_failure),
        ("L3", test_loader_cancel),
        ("W1", test_worker_success),
        ("W2", test_worker_failure),
        ("W3", test_worker_cancel),
        ("P1", test_page_worker_success),
        ("P2", test_page_worker_failure),
        ("P3", test_page_worker_cancel),
    ]
    for label, func in tests:
        try:
            func()
        except Exception as exc:
            fail("%s 执行异常" % label, "%s: %s" % (type(exc).__name__, exc))
            import traceback
            traceback.print_exc()
    if keep_alive:
        fail("存在保留对象", "KEEP_ALIVE=%d" % len(keep_alive))
    print("\nSUMMARY: %d passed, %d failed, %d skipped" % (passed, failed, skipped))
    print("KEEP_ALIVE=%d" % len(keep_alive))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
