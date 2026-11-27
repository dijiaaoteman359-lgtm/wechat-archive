# -*- coding: utf-8 -*-
"""E5-GAP-04：SearchPage Loader / SearchWorker 真实 start() 异常专项补测。

覆盖 T53 的四个场景：
- A：Loader.start() 从未启动线程，直接抛异常。
- B：SearchWorker.start() 从未启动线程，直接抛异常。
- C：Loader.start() 已真实启动线程，随后抛异常。
- D：SearchWorker.start() 已真实启动线程，随后抛异常。

边界：
- 不修改生产源码、既有测试或 wechatauto/db.py。
- 使用真实 PySide6 QApplication、真实 SearchPage、真实 QThread 子类。
- 仅通过测试专用 QThread 子类覆写 start()/run()/deleteLater() 制造启动异常和观察；
  不替换 isRunning()/isFinished()/wait()，不使用 Mock/FakeThread。
- 不使用 terminate()、不使用 time.sleep() 猜测线程时序。
- 所有等待有界；线程无法确认退出时保留对象引用，不销毁。
"""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"

import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QApplication

import gui.pages.search_page as search_mod
from gui.pages.search_page import (
    SearchPage,
    INIT,
    READY,
    LOAD_FAILED,
    SEARCHING,
    SEARCH_FAILED,
    CANCELLED,
    LOADING_CHATS,
)
from gui.workers.chat_list_loader import ChatListLoader
from gui.workers.search_worker import SearchWorker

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


def pump_events(rounds=6):
    for _ in range(rounds):
        app.processEvents(QEventLoop.AllEvents, 20)


def pump_for(milliseconds):
    """按有界时间推进 Qt 事件循环；不调用 time.sleep()。"""
    deadline = time.monotonic() + milliseconds / 1000.0
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.AllEvents, 20)


def pump_until(predicate, timeout_ms, phase, diagnostic=None):
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.AllEvents, 20)
        if predicate():
            return True
    app.processEvents(QEventLoop.AllEvents, 20)
    result = bool(predicate())
    if not result:
        print("  DIAG timeout: %s" % phase)
        if diagnostic is not None:
            try:
                print("  DIAG state: %s" % diagnostic())
            except Exception as exc:
                print("  DIAG state error: %s: %s" % (type(exc).__name__, exc))
    return result


def thread_state(thread):
    """用真实 QThread API 读取状态；wait(0) 也记录为证据。"""
    result = {
        "class": type(thread).__name__ if thread is not None else None,
        "exists": thread is not None,
        "running": None,
        "finished": None,
        "wait0": None,
        "errors": [],
    }
    if thread is None:
        return result
    for key, method in (("running", "isRunning"),
                        ("finished", "isFinished"),
                        ("wait0", "wait")):
        try:
            if key == "wait0":
                result[key] = bool(thread.wait(0))
            else:
                result[key] = bool(getattr(thread, method)())
        except Exception as exc:
            result["errors"].append("%s: %s: %s" % (key, type(exc).__name__, exc))
    return result


def wait_thread_stopped(thread, timeout_ms=5000):
    """始终执行真实 QThread.wait(timeout_ms)，再核验 finished/running。"""
    if thread is None:
        return False
    wait_ok = False
    try:
        wait_ok = bool(thread.wait(timeout_ms))
    except RuntimeError as exc:
        print("  DIAG thread.wait RuntimeError: %s" % exc)
        return False
    if not wait_ok:
        print("  DIAG thread.wait did not confirm exit within %d ms" % timeout_ms)
    try:
        finished = bool(thread.isFinished())
        running = bool(thread.isRunning())
    except RuntimeError as exc:
        print("  DIAG thread state after wait RuntimeError: %s" % exc)
        return False
    print("  [WAIT] class=%s timeout_ms=%d wait_return=%r isFinished=%r isRunning=%r"
          % (type(thread).__name__, timeout_ms, wait_ok, finished, running))
    stopped = wait_ok and finished and not running
    if stopped:
        pump_events(4)
    return stopped


class StartInjection(Exception):
    """测试专用启动异常对象。"""


class CancelCounter:
    """在真实线程实例上计数 cancel()，随后调用原始方法。"""

    def __init__(self, thread):
        self.calls = 0
        self.original = thread.cancel

        def counted():
            self.calls += 1
            return self.original()

        thread.cancel = counted


class ProbeLoader(ChatListLoader):
    """真实 ChatListLoader 子类；按 mode 决定不启动或启动后抛异常。"""

    mode = "never"

    def __init__(self, factory, parent=None):
        super().__init__(factory, parent=parent)
        self.start_calls = 0
        self.raised_exc = None
        self.delete_calls = 0
        self.started_received = 0
        self.finished_received = 0
        self.run_entered = threading.Event()
        self.started.connect(self._mark_started)
        self.finished.connect(self._mark_finished)

    def _mark_started(self):
        self.started_received += 1

    def _mark_finished(self):
        self.finished_received += 1

    def run(self):
        self.run_entered.set()
        return super().run()

    def start(self):
        self.start_calls += 1
        if self.mode == "never":
            self.raised_exc = StartInjection("Loader.start() injected before start")
            raise self.raised_exc

        super().start()
        if not self.run_entered.wait(1.5):
            self.raised_exc = StartInjection("Loader.run() did not start in time")
            raise self.raised_exc
        entered = getattr(self._factory, "start_entered", None)
        if entered is not None and not entered.wait(2.0):
            self.raised_exc = StartInjection("Loader data source did not enter in time")
            raise self.raised_exc
        self.raised_exc = StartInjection("Loader.start() injected after real start")
        raise self.raised_exc

    def deleteLater(self):
        self.delete_calls += 1
        return super().deleteLater()


class ProbeWorker(SearchWorker):
    """真实 SearchWorker 子类；按 mode 决定不启动或启动后抛异常。"""

    mode = "never"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.start_calls = 0
        self.raised_exc = None
        self.delete_calls = 0
        self.started_received = 0
        self.finished_received = 0
        self.run_entered = threading.Event()
        self.started.connect(self._mark_started)
        self.finished.connect(self._mark_finished)

    def _mark_started(self):
        self.started_received += 1

    def _mark_finished(self):
        self.finished_received += 1

    def run(self):
        self.run_entered.set()
        return super().run()

    def start(self):
        self.start_calls += 1
        if self.mode == "never":
            self.raised_exc = StartInjection("SearchWorker.start() injected before start")
            raise self.raised_exc

        super().start()
        if not self.run_entered.wait(1.5):
            self.raised_exc = StartInjection("SearchWorker.run() did not start in time")
            raise self.raised_exc
        entered = getattr(self._factory, "start_entered", None)
        if entered is not None and not entered.wait(2.0):
            self.raised_exc = StartInjection("SearchWorker data source did not enter in time")
            raise self.raised_exc
        self.raised_exc = StartInjection("SearchWorker.start() injected after real start")
        raise self.raised_exc

    def deleteLater(self):
        self.delete_calls += 1
        return super().deleteLater()


class SimpleDataSource:
    def __init__(self, chats):
        self.chats = chats
        self.list_calls = 0
        self.get_calls = 0
        self.close_calls = 0
        self.list_thread_id = None
        self.close_thread_id = None

    def list_message_chats(self):
        self.list_calls += 1
        self.list_thread_id = threading.get_ident()
        return list(self.chats)

    def get_messages(self, user, limit=1000, offset=0):
        self.get_calls += 1
        return []

    def close(self):
        self.close_calls += 1
        self.close_thread_id = threading.get_ident()


class BlockingDataSource(SimpleDataSource):
    def __init__(self, chats, entered, release):
        super().__init__(chats)
        self.entered = entered
        self.release = release

    def list_message_chats(self):
        self.list_calls += 1
        self.list_thread_id = threading.get_ident()
        self.entered.set()
        if not self.release.wait(15.0):
            raise RuntimeError("controlled data source release timeout")
        return list(self.chats)


class SimpleFactory:
    def __init__(self, chats):
        self.chats = chats
        self.create_calls = 0
        self.instances = []

    def create(self):
        ds = SimpleDataSource(self.chats)
        self.instances.append(ds)
        self.create_calls += 1
        return ds


class BlockingFactory:
    def __init__(self, entered, release, chats):
        self.entered = entered
        self.release = release
        self.chats = chats
        self.start_entered = entered
        self.create_calls = 0
        self.instances = []

    def create(self):
        ds = BlockingDataSource(self.chats, self.entered, self.release)
        self.instances.append(ds)
        self.create_calls += 1
        return ds


class TwoStageFactory:
    """第一次 create 返回普通 Loader 数据源；第二次返回可控阻塞 Worker 数据源。"""

    def __init__(self, entered, release, chats, loader_chats):
        self.entered = entered
        self.release = release
        self.chats = chats
        self.loader_chats = loader_chats
        self.start_entered = entered
        self.create_calls = 0
        self.instances = []

    def create(self):
        idx = self.create_calls
        self.create_calls += 1
        if idx == 0:
            ds = SimpleDataSource(self.loader_chats)
        elif idx == 1:
            ds = BlockingDataSource(self.chats, self.entered, self.release)
        else:
            raise RuntimeError("unexpected create() call index %d" % idx)
        self.instances.append(ds)
        return ds


class SpySearchPage(SearchPage):
    """记录公共异常入口、丢弃/清理分支和状态信号；生产逻辑仍由 super() 执行。"""

    def __init__(self, parent=None, data_source_factory=None):
        self.spy_start_calls = []
        self.discard_records = []
        self.cleanup_records = []
        self.state_emissions = 0
        super().__init__(parent=parent, data_source_factory=data_source_factory)
        self.background_state_changed.connect(self._count_state)

    def _count_state(self):
        self.state_emissions += 1

    def _handle_start_exception(self, kind, thread, meta, exc):
        record = {
            "kind": kind,
            "thread": thread,
            "meta": meta,
            "exc": exc,
            "state_before": meta.get("start_state") if meta is not None else None,
            "thread_ref_before": self._record(kind)[0],
            "meta_ref_before": self._record(kind)[1],
        }
        result = super()._handle_start_exception(kind, thread, meta, exc)
        record["state_after"] = meta.get("start_state") if meta is not None else None
        record["thread_ref_after"] = self._record(kind)[0]
        record["meta_ref_after"] = self._record(kind)[1]
        self.spy_start_calls.append(record)
        return result

    def _discard_unstarted(self, kind, thread, meta):
        record = {
            "kind": kind,
            "thread": thread,
            "meta": meta,
            "thread_state": thread_state(thread),
            "start_state": meta.get("start_state") if meta is not None else None,
        }
        result = super()._discard_unstarted(kind, thread, meta)
        self.discard_records.append(record)
        return result

    def _finish_cleanup(self, kind, thread, meta):
        record = {
            "kind": kind,
            "thread": thread,
            "meta": meta,
            "thread_state": thread_state(thread),
            "join_confirmed": meta.get("join_confirmed") if meta is not None else None,
        }
        result = super()._finish_cleanup(kind, thread, meta)
        self.cleanup_records.append(record)
        return result


def safe_repr(value):
    try:
        return repr(value)
    except Exception as exc:
        return "<%s repr unavailable: %s>" % (type(value).__name__, type(exc).__name__)


def cleanup_summary(record):
    if not record:
        return None
    return {
        "kind": record.get("kind"),
        "thread_class": type(record.get("thread")).__name__,
        "join_confirmed": record.get("join_confirmed"),
        "thread_state": record.get("thread_state"),
    }


def evidence(tag, **values):
    parts = ["%s=%s" % (key, safe_repr(value)) for key, value in values.items()]
    print("  [EVIDENCE] %s %s" % (tag, " ".join(parts)))


def wait_page_idle(page, timeout_ms=4000):
    return pump_until(
        lambda: page._loader is None and page._worker is None and page.is_background_idle(),
        timeout_ms,
        "page idle",
        lambda: {
            "loader": thread_state(page._loader),
            "worker": thread_state(page._worker),
            "loader_meta": page._loader_meta,
            "worker_meta": page._worker_meta,
            "cleanup_pending": page._cleanup_pending,
            "loader_pending_close": page._loader_pending_close,
            "idle": page.is_background_idle(),
        },
    )


def safe_cleanup(page, threads, events, factory, label):
    """释放阻塞事件、等待线程、确认页面空闲；失败时保留全部必要引用。"""
    for event in events:
        if event is not None:
            event.set()
    for thread in threads:
        if thread is None:
            continue
        try:
            if thread.isRunning():
                thread.wait(3000)
        except RuntimeError:
            pass
    pump_events(4)

    safe = True
    try:
        safe = bool(page is not None and page.is_background_idle())
    except Exception:
        safe = False
    for thread in threads:
        if thread is None:
            continue
        try:
            if thread.isRunning():
                safe = False
        except RuntimeError:
            pass

    if safe:
        try:
            page.deleteLater()
            pump_events(4)
        except Exception as exc:
            print("  DIAG page deleteLater failed: %s: %s" % (type(exc).__name__, exc))
    else:
        keep_alive.append({
            "label": label,
            "page": page,
            "threads": list(threads),
            "events": list(events),
            "factory": factory,
        })
        print("  DIAG %s cleanup deferred: live thread/page retained" % label)


# ============ 场景 A ============
def test_a_loader_start_throws_without_start():
    print("\n[A] Loader.start() 抛异常，线程从未启动")
    original_loader = search_mod.ChatListLoader
    ProbeLoader.mode = "never"
    factory = SimpleFactory([{"username": "chat_a", "name": "会话A", "message_count": 1}])
    page = None
    loader = None
    counter = None
    try:
        search_mod.ChatListLoader = ProbeLoader
        page = SpySearchPage(data_source_factory=factory)
        loader = page._loader
        meta = page._loader_meta
        recs = page.spy_start_calls

        ok("Loader 是真实 ChatListLoader 子类", isinstance(loader, ChatListLoader))
        ok("Loader.start() 被真实调用一次", loader is not None and loader.start_calls == 1)
        ok("公共异常入口被调用一次", len(recs) == 1)
        rec = recs[0] if recs else {}
        ok("公共入口 kind=loader", rec.get("kind") == "loader", "kind=%r" % rec.get("kind"))
        ok("公共入口 thread 身份正确", rec.get("thread") is loader)
        ok("公共入口 meta 身份正确", rec.get("meta") is meta)
        ok("公共入口异常对象身份正确", rec.get("exc") is loader.raised_exc)
        ok("公共入口后 meta 进入 pending", rec.get("state_after") == "pending")
        ok("构造后 Loader/meta 引用保留",
           page._loader is loader and page._loader_meta is meta)
        ok("构造后 start_timer 活跃且 join_timer 不存在",
           meta is not None and meta["start_timer"] is not None
           and meta["start_timer"].isActive() and meta["join_timer"] is None)

        counter = CancelCounter(loader)
        pump_for(1000)
        in_window_state = thread_state(loader)
        ok("确认期限内 Loader 引用保留",
           page._loader is loader and page._loader_meta is meta)
        ok("确认期限内 start_timer 仍活跃",
           meta["start_timer"] is not None and meta["start_timer"].isActive())
        ok("确认期限内未调用 discard_unstarted", len(page.discard_records) == 0)
        ok("确认期限内未调用 deleteLater", loader.delete_calls == 0)
        ok("确认期限内未发送 cancel", counter.calls == 0 and not loader._cancel.is_set())
        ok("确认期限内未收到 started", loader.started_received == 0)
        ok("确认期限内未收到 finished", loader.finished_received == 0)
        ok("确认期限内真实状态为未运行/未 finished/wait(0)=True",
           in_window_state["running"] is False
           and in_window_state["finished"] is False
           and in_window_state["wait0"] is True,
           "state=%r" % in_window_state)
        evidence("A_within_deadline",
                 kind=rec.get("kind"),
                 start_calls=loader.start_calls,
                 state=in_window_state,
                 delete_calls=loader.delete_calls,
                 cancel_calls=counter.calls,
                 start_timer_active=meta["start_timer"].isActive() if meta["start_timer"] else None,
                 discard_calls=len(page.discard_records))

        final_ok = pump_until(lambda: page._loader is None, 2600, "A discard")
        ok("到期后 Loader 引用被清理", final_ok and page._loader is None)
        ok("到期后 Loader meta 被清理", page._loader_meta is None)
        ok("Loader pending_close 已复位", page._loader_pending_close is False)
        ok("页面进入 LOAD_FAILED", page._state == LOAD_FAILED, "state=%r" % page._state)
        ok("页面按钮符合未启动 Loader 失败态",
           not page.search_btn.isEnabled()
           and not page.cancel_btn.isEnabled()
           and not page.export_btn.isEnabled())
        ok("页面最终空闲", page.is_background_idle())
        ok("页面发出状态变化通知", page.state_emissions > 0)
        ok("进入 _discard_unstarted 恰一次", len(page.discard_records) == 1)
        discard = page.discard_records[0] if page.discard_records else {}
        ok("丢弃记录 kind=loader", discard.get("kind") == "loader")
        ok("丢弃记录 thread 身份正确", discard.get("thread") is loader)
        ok("丢弃记录 meta 身份正确", discard.get("meta") is meta)
        ok("丢弃时真实状态从未启动组合",
           discard.get("thread_state", {}).get("running") is False
           and discard.get("thread_state", {}).get("finished") is False
           and discard.get("thread_state", {}).get("wait0") is True,
           "state=%r" % discard.get("thread_state"))
        ok("丢弃后 start_timer/join_timer 均已停止",
           meta["start_timer"] is None and meta["join_timer"] is None)
        ok("最终才调用 deleteLater", loader.delete_calls == 1)
        ok("全程未发送 cancel", counter.calls == 0 and not loader._cancel.is_set())
        ok("未启动线程未被错误送入取消分支", counter.calls == 0)
        ok("Loader 真实线程从未启动", loader.started_received == 0
           and loader.finished_received == 0
           and not loader.run_entered.is_set())
        ok("Loader 数据源未被创建", factory.create_calls == 0)
        evidence("A_final",
                 start_calls=loader.start_calls,
                 delete_calls=loader.delete_calls,
                 cancel_calls=counter.calls,
                 discard=discard.get("thread_state"),
                 state=page._state,
                 idle=page.is_background_idle(),
                 started=loader.started_received,
                 finished=loader.finished_received)
    finally:
        safe_cleanup(page, [loader], [], factory, "A")
        search_mod.ChatListLoader = original_loader


# ============ 场景 B ============
def test_b_worker_start_throws_without_start():
    print("\n[B] SearchWorker.start() 抛异常，线程从未启动")
    original_worker = search_mod.SearchWorker
    ProbeWorker.mode = "never"
    factory = SimpleFactory([{"username": "chat_b", "name": "会话B", "message_count": 1}])
    page = None
    worker = None
    counter = None
    try:
        search_mod.SearchWorker = ProbeWorker
        page = SpySearchPage(data_source_factory=factory)
        ready_ok = wait_page_idle(page, 3000)
        ok("Loader 正常完成且页面初始空闲", ready_ok)
        ok("Loader 正常完成并进入 READY", page._state == READY,
           "state=%r" % page._state)
        ok("Loader 数据源正常关闭", factory.instances and factory.instances[0].close_calls == 1)
        page.kw_edit.setText("needle")
        page._start()

        worker = page._worker
        meta = page._worker_meta
        recs = page.spy_start_calls
        ok("Worker 是真实 SearchWorker 子类", isinstance(worker, SearchWorker))
        ok("Worker.start() 被真实调用一次", worker is not None and worker.start_calls == 1)
        ok("公共异常入口被调用一次", len(recs) == 1)
        rec = recs[0] if recs else {}
        ok("公共入口 kind=worker", rec.get("kind") == "worker", "kind=%r" % rec.get("kind"))
        ok("公共入口 thread 身份正确", rec.get("thread") is worker)
        ok("公共入口 meta 身份正确", rec.get("meta") is meta)
        ok("公共入口异常对象身份正确", rec.get("exc") is worker.raised_exc)
        ok("公共入口后 meta 进入 pending", rec.get("state_after") == "pending")
        ok("启动后 Worker/meta 引用保留",
           page._worker is worker and page._worker_meta is meta)
        ok("启动后清理标记为忙碌", page._cleanup_pending is True)
        ok("启动后 start_timer 活跃且 join_timer 不存在",
           meta is not None and meta["start_timer"] is not None
           and meta["start_timer"].isActive() and meta["join_timer"] is None)
        ok("启动后页面处于 SEARCHING", page._state == SEARCHING)
        ok("启动后按钮为搜索中状态",
           not page.search_btn.isEnabled() and page.cancel_btn.isEnabled())

        counter = CancelCounter(worker)
        pump_for(1000)
        in_window_state = thread_state(worker)
        ok("确认期限内 Worker 引用保留",
           page._worker is worker and page._worker_meta is meta)
        ok("确认期限内 start_timer 仍活跃",
           meta["start_timer"] is not None and meta["start_timer"].isActive())
        ok("确认期限内未调用 discard_unstarted", len(page.discard_records) == 0)
        ok("确认期限内未调用 deleteLater", worker.delete_calls == 0)
        ok("确认期限内未发送 cancel", counter.calls == 0 and not worker._cancel.is_set())
        ok("确认期限内未收到 started", worker.started_received == 0)
        ok("确认期限内未收到 finished", worker.finished_received == 0)
        ok("确认期限内真实状态为未运行/未 finished/wait(0)=True",
           in_window_state["running"] is False
           and in_window_state["finished"] is False
           and in_window_state["wait0"] is True,
           "state=%r" % in_window_state)
        evidence("B_within_deadline",
                 kind=rec.get("kind"),
                 start_calls=worker.start_calls,
                 state=in_window_state,
                 delete_calls=worker.delete_calls,
                 cancel_calls=counter.calls,
                 cleanup_pending=page._cleanup_pending,
                 start_timer_active=meta["start_timer"].isActive() if meta["start_timer"] else None,
                 discard_calls=len(page.discard_records))

        final_ok = pump_until(lambda: page._worker is None, 2600, "B discard")
        ok("到期后 Worker 引用被清理", final_ok and page._worker is None)
        ok("到期后 Worker meta 被清理", page._worker_meta is None)
        ok("Worker 清理标记已复位", page._cleanup_pending is False)
        ok("页面进入 SEARCH_FAILED", page._state == SEARCH_FAILED,
           "state=%r" % page._state)
        ok("页面按钮符合未启动 Worker 失败态",
           page.search_btn.isEnabled()
           and not page.cancel_btn.isEnabled()
           and not page.export_btn.isEnabled())
        ok("页面最终空闲", page.is_background_idle())
        ok("页面发出状态变化通知", page.state_emissions > 0)
        ok("进入 _discard_unstarted 恰一次", len(page.discard_records) == 1)
        discard = page.discard_records[0] if page.discard_records else {}
        ok("丢弃记录 kind=worker", discard.get("kind") == "worker")
        ok("丢弃记录 thread 身份正确", discard.get("thread") is worker)
        ok("丢弃记录 meta 身份正确", discard.get("meta") is meta)
        ok("丢弃时真实状态从未启动组合",
           discard.get("thread_state", {}).get("running") is False
           and discard.get("thread_state", {}).get("finished") is False
           and discard.get("thread_state", {}).get("wait0") is True,
           "state=%r" % discard.get("thread_state"))
        ok("丢弃后 start_timer/join_timer 均已停止",
           meta["start_timer"] is None and meta["join_timer"] is None)
        ok("最终才调用 deleteLater", worker.delete_calls == 1)
        ok("全程未发送 cancel", counter.calls == 0 and not worker._cancel.is_set())
        ok("未启动 Worker 未被错误送入取消分支", counter.calls == 0)
        ok("Worker 真实线程从未启动", worker.started_received == 0
           and worker.finished_received == 0
           and not worker.run_entered.is_set())
        ok("Worker 数据源未被创建", factory.create_calls == 1)
        evidence("B_final",
                 start_calls=worker.start_calls,
                 delete_calls=worker.delete_calls,
                 cancel_calls=counter.calls,
                 discard=discard.get("thread_state"),
                 state=page._state,
                 idle=page.is_background_idle(),
                 cleanup_pending=page._cleanup_pending,
                 started=worker.started_received,
                 finished=worker.finished_received)
    finally:
        safe_cleanup(page, [worker], [], factory, "B")
        search_mod.SearchWorker = original_worker


# ============ 场景 C ============
def test_c_loader_starts_then_throws():
    print("\n[C] Loader.start() 已启动真实线程，随后抛异常")
    original_loader = search_mod.ChatListLoader
    ProbeLoader.mode = "started_fail"
    entered = threading.Event()
    release = threading.Event()
    factory = BlockingFactory(
        entered, release,
        [{"username": "chat_c", "name": "会话C", "message_count": 1}])
    page = None
    loader = None
    counter = None
    try:
        search_mod.ChatListLoader = ProbeLoader
        page = SpySearchPage(data_source_factory=factory)
        loader = page._loader
        meta = page._loader_meta
        recs = page.spy_start_calls

        ok("Loader 是真实 ChatListLoader 子类", isinstance(loader, ChatListLoader))
        ok("Loader.start() 被真实调用一次", loader is not None and loader.start_calls == 1)
        ok("Loader 真实线程已进入 run/data source", loader.run_entered.is_set() and entered.is_set())
        ok("公共异常入口被调用一次", len(recs) == 1)
        rec = recs[0] if recs else {}
        ok("公共入口 kind=loader", rec.get("kind") == "loader")
        ok("公共入口 thread 身份正确", rec.get("thread") is loader)
        ok("公共入口 meta 身份正确", rec.get("meta") is meta)
        ok("公共入口异常对象身份正确", rec.get("exc") is loader.raised_exc)
        ok("异常时线程仍被引用", page._loader is loader and page._loader_meta is meta)
        counter = CancelCounter(loader)
        started_ok = pump_until(lambda: loader.started_received >= 1, 1000, "C started")
        ok("真实 started 信号已收到", started_ok and loader.started_received == 1)
        state_ok = pump_until(
            lambda: meta["start_state"] == "running" and counter.calls >= 1,
            1600, "C running/cancel",
            lambda: {"meta": meta, "state": thread_state(loader)})
        ok("公共处理将线程识别为 running", state_ok and meta["start_state"] == "running")
        ok("运行中分支停止 start_timer",
           meta["start_timer"] is None and meta["join_timer"] is None)
        ok("运行中分支未调用 discard_unstarted", len(page.discard_records) == 0)
        ok("运行中分支未提前 deleteLater", loader.delete_calls == 0)
        ok("运行中分支保留 Loader/meta 引用",
           page._loader is loader and page._loader_meta is meta)
        ok("运行中分支页面非空闲", not page.is_background_idle())
        running_state = thread_state(loader)
        ok("running 状态来自真实 QThread",
           running_state["running"] is True
           and running_state["finished"] is False
           and running_state["wait0"] is False,
           "state=%r" % running_state)
        ok("真实 cancel 已发送一次", counter.calls == 1 and loader._cancel.is_set())
        ok("cancel_sent 已置 True", meta["cancel_sent"] is True)
        page._cancel_once("loader")
        page._cancel_once("loader")
        ok("重复取消确认不重复发送 cancel", counter.calls == 1)
        evidence("C_running",
                 start_calls=loader.start_calls,
                 started=loader.started_received,
                 state=running_state,
                 delete_calls=loader.delete_calls,
                 cancel_calls=counter.calls,
                 cancel_sent=meta["cancel_sent"],
                 discard_calls=len(page.discard_records),
                 page_idle=page.is_background_idle())

        release.set()
        loader_wait = wait_thread_stopped(loader, 5000)
        ok("Loader 真实 wait() 确认退出", loader_wait)
        page_idle = wait_page_idle(page, 3000)
        ok("Loader 最终完成 join 清理", page_idle and page._loader is None)
        ok("Loader meta 最终清理", page._loader_meta is None)
        ok("Loader pending_close 复位", page._loader_pending_close is False)
        ok("Loader finished 信号收到一次", loader.finished_received == 1,
           "finished=%d" % loader.finished_received)
        ok("页面最终空闲", page.is_background_idle())
        ok("页面发出状态变化通知", page.state_emissions > 0)
        ok("_discard_unstarted 未被调用", len(page.discard_records) == 0)
        ok("cleanup 记录 join_confirmed=True",
           page.cleanup_records and page.cleanup_records[-1]["join_confirmed"] is True)
        ok("最终才调用 deleteLater", loader.delete_calls == 1)
        ok("数据源在线程内关闭一次", factory.instances[0].close_calls == 1)
        ok("最终 cancel 仍只发送一次", counter.calls == 1)
        evidence("C_final",
                 wait_result=loader_wait,
                 delete_calls=loader.delete_calls,
                 close_calls=factory.instances[0].close_calls,
                 finished=loader.finished_received,
                 cleanup=cleanup_summary(page.cleanup_records[-1] if page.cleanup_records else None),
                 page_idle=page.is_background_idle(),
                 state=page._state)
    finally:
        safe_cleanup(page, [loader], [release], factory, "C")
        search_mod.ChatListLoader = original_loader


# ============ 场景 D ============
def test_d_worker_starts_then_throws():
    print("\n[D] SearchWorker.start() 已启动真实线程，随后抛异常")
    original_worker = search_mod.SearchWorker
    ProbeWorker.mode = "started_fail"
    entered = threading.Event()
    release = threading.Event()
    factory = TwoStageFactory(
        entered, release,
        [{"username": "chat_d", "name": "会话D", "message_count": 1}],
        [{"username": "loader_d", "name": "会话列表D", "message_count": 1}])
    page = None
    worker = None
    counter = None
    try:
        page = SpySearchPage(data_source_factory=factory)
        ready_ok = wait_page_idle(page, 3000)
        ok("Loader 正常完成且页面初始空闲", ready_ok)
        ok("Loader 正常完成并进入 READY", page._state == READY,
           "state=%r" % page._state)
        ok("Loader 数据源正常关闭", factory.instances[0].close_calls == 1)

        search_mod.SearchWorker = ProbeWorker
        page.kw_edit.setText("needle")
        page._start()
        worker = page._worker
        meta = page._worker_meta
        recs = page.spy_start_calls
        ok("Worker 是真实 SearchWorker 子类", isinstance(worker, SearchWorker))
        ok("Worker.start() 被真实调用一次", worker is not None and worker.start_calls == 1)
        ok("Worker 真实线程已进入 run/data source",
           worker.run_entered.is_set() and entered.is_set())
        ok("公共异常入口被调用一次", len(recs) == 1)
        rec = recs[0] if recs else {}
        ok("公共入口 kind=worker", rec.get("kind") == "worker")
        ok("公共入口 thread 身份正确", rec.get("thread") is worker)
        ok("公共入口 meta 身份正确", rec.get("meta") is meta)
        ok("公共入口异常对象身份正确", rec.get("exc") is worker.raised_exc)
        ok("异常时 Worker/meta 引用保留",
           page._worker is worker and page._worker_meta is meta)
        counter = CancelCounter(worker)
        started_ok = pump_until(lambda: worker.started_received >= 1, 1000, "D started")
        ok("真实 started 信号已收到", started_ok and worker.started_received == 1)
        state_ok = pump_until(
            lambda: meta["start_state"] == "running" and counter.calls >= 1,
            1600, "D running/cancel",
            lambda: {"meta": meta, "state": thread_state(worker)})
        ok("公共处理将线程识别为 running", state_ok and meta["start_state"] == "running")
        ok("运行中分支停止 start_timer",
           meta["start_timer"] is None and meta["join_timer"] is None)
        ok("运行中分支未调用 discard_unstarted", len(page.discard_records) == 0)
        ok("运行中分支未提前 deleteLater", worker.delete_calls == 0)
        ok("运行中分支保留 Worker/meta 引用",
           page._worker is worker and page._worker_meta is meta)
        ok("运行中分支页面非空闲", not page.is_background_idle())
        running_state = thread_state(worker)
        ok("running 状态来自真实 QThread",
           running_state["running"] is True
           and running_state["finished"] is False
           and running_state["wait0"] is False,
           "state=%r" % running_state)
        ok("真实 cancel 已发送一次", counter.calls == 1 and worker._cancel.is_set())
        ok("cancel_sent 已置 True", meta["cancel_sent"] is True)
        page._cancel_once("worker")
        page._cancel_once("worker")
        ok("重复取消确认不重复发送 cancel", counter.calls == 1)
        evidence("D_running",
                 start_calls=worker.start_calls,
                 started=worker.started_received,
                 state=running_state,
                 delete_calls=worker.delete_calls,
                 cancel_calls=counter.calls,
                 cancel_sent=meta["cancel_sent"],
                 discard_calls=len(page.discard_records),
                 page_idle=page.is_background_idle())

        release.set()
        worker_wait = wait_thread_stopped(worker, 5000)
        ok("Worker 真实 wait() 确认退出", worker_wait)
        page_idle = wait_page_idle(page, 3000)
        ok("Worker 最终完成 join 清理", page_idle and page._worker is None)
        ok("Worker meta 最终清理", page._worker_meta is None)
        ok("Worker 清理标记复位", page._cleanup_pending is False)
        ok("Worker finished 信号收到一次", worker.finished_received == 1,
           "finished=%d" % worker.finished_received)
        ok("页面最终空闲", page.is_background_idle())
        ok("页面发出状态变化通知", page.state_emissions > 0)
        ok("_discard_unstarted 未被调用", len(page.discard_records) == 0)
        ok("cleanup 记录 join_confirmed=True",
           page.cleanup_records and page.cleanup_records[-1]["join_confirmed"] is True)
        ok("最终才调用 deleteLater", worker.delete_calls == 1)
        ok("Worker 数据源在线程内关闭一次", factory.instances[1].close_calls == 1)
        ok("Loader 数据源仍只关闭一次", factory.instances[0].close_calls == 1)
        ok("最终 cancel 仍只发送一次", counter.calls == 1)
        ok("页面最终状态为 CANCELLED", page._state == CANCELLED,
           "state=%r" % page._state)
        ok("页面按钮符合取消后状态",
           page.search_btn.isEnabled()
           and not page.cancel_btn.isEnabled()
           and not page.export_btn.isEnabled())
        evidence("D_final",
                 wait_result=worker_wait,
                 delete_calls=worker.delete_calls,
                 close_calls=factory.instances[1].close_calls,
                 finished=worker.finished_received,
                 cleanup=cleanup_summary(page.cleanup_records[-1] if page.cleanup_records else None),
                 page_idle=page.is_background_idle(),
                 state=page._state,
                 cleanup_pending=page._cleanup_pending)
    finally:
        safe_cleanup(page, [worker], [release], factory, "D")
        search_mod.SearchWorker = original_worker


def main():
    print("E5-GAP-04 SearchPage Loader/SearchWorker 真实 start() 异常专项补测")
    print("QT_QPA_PLATFORM=%s GUI_TEST_MODE=%s" % (
        os.environ.get("QT_QPA_PLATFORM"), os.environ.get("GUI_TEST_MODE")))
    tests = [
        ("A", test_a_loader_start_throws_without_start),
        ("B", test_b_worker_start_throws_without_start),
        ("C", test_c_loader_starts_then_throws),
        ("D", test_d_worker_starts_then_throws),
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
