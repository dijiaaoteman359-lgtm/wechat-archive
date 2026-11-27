# -*- coding: utf-8 -*-
"""E5-GAP-03：MainWindow 后台任务关闭协调专项补测。

覆盖 T59、T62—T65：
- T59：未请求关闭时，页面后台状态通知不得自行触发关闭。
- T62：真实 ChatListLoader + 真实 SearchWorker 同时运行时发起关闭，分别取消并等待全部清理。
- T63：Loader 先结束、Worker 后结束，窗口不得提前关闭。
- T64：Worker 先结束、Loader 后结束，窗口不得提前关闭。
- T65：两个真实后台任务近乎同时结束，关闭批准只发生一次。

边界：
- 不修改生产源码、既有测试或 wechatauto/db.py。
- 不使用 Mock / FakeThread 替换 QThread 的 isRunning / isFinished / wait。
- 不使用 terminate()。
- 业务终态信号不等于线程退出；QThread.finished 不等于页面已完成 join 清理。
- 测试62—65通过测试专用方式构造 SearchPage 双记录状态，验证 MainWindow 的
  防御性关闭协调能力。由于生产 SearchPage._start() 存在 Loader 守卫，该双线程
  状态不代表正常 UI 操作路径。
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
from gui.main_window import MainWindow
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


def pump_until(predicate, timeout_ms, phase, diagnostic=None):
    """推进 Qt 主线程事件循环，直到 predicate 为真或到达有界超时。"""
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


def pump_events(rounds=8):
    for _ in range(rounds):
        app.processEvents(QEventLoop.AllEvents, 20)


def evidence(tag, **values):
    """输出可核验的线程/关闭状态证据，便于日志审计。"""
    parts = ["%s=%r" % (key, value) for key, value in values.items()]
    print("  [EVIDENCE] %s %s" % (tag, " ".join(parts)))


def thread_summary(thread):
    if thread is None:
        return {"exists": False}
    result = {"exists": True, "running": None, "finished": None, "class": type(thread).__name__}
    try:
        result["running"] = bool(thread.isRunning())
    except Exception as exc:
        result["running_error"] = "%s: %s" % (type(exc).__name__, exc)
    try:
        result["finished"] = bool(thread.isFinished())
    except Exception as exc:
        result["finished_error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def wait_thread_stopped(thread, timeout_ms=5000, pump=True):
    """始终执行一次真实 QThread.wait(timeout_ms)，再核验 finished/running 状态。

    即使调用时 isFinished() 已为 True，也必须执行 wait()，确保日志中的
    “wait() 确认退出”与真实调用一致。调用点必须保证 QThread 包装仍有效；
    本函数不在 wait 前推进 Qt 事件，避免页面 deleteLater 先行生效。
    """
    if thread is None:
        return False
    wait_ok = False
    finished_now = False
    running_now = None
    try:
        wait_ok = bool(thread.wait(timeout_ms))
    except RuntimeError as exc:
        print("  DIAG thread.wait RuntimeError: %s" % exc)
        return False
    if not wait_ok:
        print("  DIAG thread.wait did not confirm exit within %d ms" % timeout_ms)
    try:
        finished_now = bool(thread.isFinished())
    except RuntimeError as exc:
        print("  DIAG thread.isFinished after wait RuntimeError: %s" % exc)
        return False
    try:
        running_now = bool(thread.isRunning())
    except RuntimeError as exc:
        print("  DIAG thread.isRunning after wait RuntimeError: %s" % exc)
        return False
    print("  [WAIT] class=%s timeout_ms=%d wait_return=%r isFinished=%r isRunning=%r"
          % (type(thread).__name__, timeout_ms, wait_ok, finished_now, running_now))
    stopped = wait_ok and finished_now and not running_now
    if pump and stopped:
        pump_events(4)
    return stopped


class CancelCounter:
    """在真实 thread 实例上观察 cancel() 调用次数，并原样调用生产方法。"""

    def __init__(self, thread):
        self.thread = thread
        self.calls = 0
        self.original = thread.cancel

        def counted():
            self.calls += 1
            return self.original()

        thread.cancel = counted


def attach_finished_counter(kind, thread, counts):
    """用闭包字典计数 QThread.finished，避免信号槽持有测试辅助对象生命周期问题。"""
    def on_finished():
        counts[kind] = counts.get(kind, 0) + 1

    thread.finished.connect(on_finished)
    return on_finished


class ControlledDataSource:
    """在 list_message_chats() 内阻塞的真实数据源；release 后返回空/有效列表。"""

    def __init__(self, role, entered, release, chats):
        self.role = role
        self.entered = entered
        self.release = release
        self.chats = chats
        self.list_calls = 0
        self.get_calls = 0
        self.close_calls = 0
        self.list_thread_id = None
        self.close_thread_id = None

    def list_message_chats(self):
        self.list_calls += 1
        self.list_thread_id = threading.get_ident()
        self.entered.set()
        if not self.release.wait(15.0):
            raise RuntimeError("%s data source release timeout" % self.role)
        return list(self.chats)

    def get_messages(self, user, limit=1000, offset=0):
        self.get_calls += 1
        return []

    def close(self):
        self.close_calls += 1
        self.close_thread_id = threading.get_ident()


class ControlledFactory:
    """按调用顺序创建 Loader / Worker 数据源；两个 DataSource 可控阻塞。"""

    def __init__(self, loader_entered, loader_release,
                 worker_entered=None, worker_release=None):
        self.loader_entered = loader_entered
        self.loader_release = loader_release
        self.worker_entered = worker_entered
        self.worker_release = worker_release
        self.create_calls = 0
        self.create_thread_ids = []
        self.instances = []

    def create(self):
        idx = self.create_calls
        self.create_calls += 1
        self.create_thread_ids.append(threading.get_ident())
        if idx == 0:
            if self.worker_entered is None:
                # T59 只用 Loader；仍然使用独立角色，避免误把后续调用当成 Worker。
                ds = ControlledDataSource(
                    "loader", self.loader_entered, self.loader_release,
                    [{"username": "loader_chat", "name": "会话列表", "message_count": 1}],
                )
            else:
                ds = ControlledDataSource(
                    "loader", self.loader_entered, self.loader_release,
                    [{"username": "loader_chat", "name": "会话列表", "message_count": 1}],
                )
        else:
            if self.worker_entered is None:
                raise RuntimeError("unexpected create() call for worker")
            ds = ControlledDataSource(
                "worker", self.worker_entered, self.worker_release,
                [{"username": "worker_chat", "name": "搜索会话", "message_count": 1}],
            )
        self.instances.append(ds)
        return ds


class ObservedMainWindow(MainWindow):
    """记录 closeEvent / _recheck_close 的真实触发，不改变生产关闭逻辑。"""

    def __init__(self, factory=None):
        self.close_records = []
        self.recheck_calls = 0
        self.accepted_events = 0
        self.rejected_events = 0
        self.final_closed = threading.Event()
        super().__init__(factory=factory)

    def _recheck_close(self):
        self.recheck_calls += 1
        return super()._recheck_close()

    def closeEvent(self, event):
        requested_before = self._close_requested
        approved_before = self._close_approved
        super().closeEvent(event)
        accepted = bool(event.isAccepted())
        self.close_records.append({
            "accepted": accepted,
            "requested_before": requested_before,
            "approved_before": approved_before,
            "requested_after": self._close_requested,
            "approved_after": self._close_approved,
        })
        if accepted:
            self.accepted_events += 1
            self.final_closed.set()
        else:
            self.rejected_events += 1


def make_window(factory):
    window = ObservedMainWindow(factory=factory)
    window.show()
    pump_events(4)
    return window


def start_worker(page, factory, finished_counts):
    """按生产 SearchPage._start() 的信号接线构造并登记真实 SearchWorker。"""
    worker = SearchWorker("needle", None, data_source_factory=factory)
    meta = page._new_meta()
    page._set_record("worker", worker, meta)
    page._cleanup_pending = True
    page._state = search_mod.SEARCHING
    page.search_btn.setEnabled(False)
    page.cancel_btn.setEnabled(True)
    page.export_btn.setEnabled(False)

    worker.progress.connect(page._on_progress)
    worker.log.connect(lambda _m: None)
    worker.result_ready.connect(page._on_results)
    worker.finished_ok.connect(page._on_done)
    worker.failed.connect(page._on_failed)
    worker.cancelled.connect(page._on_cancelled)
    worker.finished.connect(page._on_thread_finished)
    worker.started.connect(page._on_worker_started)

    started = threading.Event()
    worker.started.connect(lambda: started.set())
    attach_finished_counter("worker", worker, finished_counts)

    worker.start()
    return worker, meta, started


def build_two_task_window():
    """创建真实 MainWindow + 真实 Loader + 真实 SearchWorker 的测试夹具。"""
    loader_entered = threading.Event()
    loader_release = threading.Event()
    worker_entered = threading.Event()
    worker_release = threading.Event()
    factory = ControlledFactory(loader_entered, loader_release,
                                worker_entered, worker_release)
    window = make_window(factory)

    loader = window.search._loader
    loader_meta = window.search._loader_meta
    finished_counts = {"loader": 0, "worker": 0}
    if loader is not None:
        attach_finished_counter("loader", loader, finished_counts)
    if not loader_entered.wait(3.0):
        print("  DIAG Loader did not enter list_message_chats()")
    loader_cancel = CancelCounter(loader) if loader is not None else None

    worker, worker_meta, worker_started = start_worker(
        window.search, factory, finished_counts)
    worker_cancel = CancelCounter(worker)

    started_ok = pump_until(lambda: worker_started.is_set(), 3000, "worker started")
    if not started_ok:
        print("  DIAG Worker did not emit started")
    if not worker_entered.wait(3.0):
        print("  DIAG Worker did not enter list_message_chats()")

    return {
        "window": window,
        "factory": factory,
        "loader": loader,
        "loader_meta": loader_meta,
        "loader_cancel": loader_cancel,
        "finished_counts": finished_counts,
        "worker": worker,
        "worker_meta": worker_meta,
        "worker_cancel": worker_cancel,
        "worker_started": started_ok,
        "loader_entered": loader_entered,
        "worker_entered": worker_entered,
        "loader_release": loader_release,
        "worker_release": worker_release,
    }


def wait_page_cleanup(page, timeout_ms=5000):
    return pump_until(
        lambda: page._loader is None and page._worker is None and page.is_background_idle(),
        timeout_ms,
        "page join cleanup",
        lambda: {
            "loader": thread_summary(page._loader),
            "worker": thread_summary(page._worker),
            "loader_meta": page._loader_meta,
            "worker_meta": page._worker_meta,
            "cleanup_pending": page._cleanup_pending,
            "loader_pending_close": page._loader_pending_close,
            "idle": page.is_background_idle(),
        },
    )


def wait_final_close(window, timeout_ms=5000):
    return pump_until(
        lambda: window.final_closed.is_set(),
        timeout_ms,
        "MainWindow final accepted close",
        lambda: {
            "requested": window._close_requested,
            "approved": window._close_approved,
            "accepted_events": window.accepted_events,
            "rejected_events": window.rejected_events,
            "recheck_calls": window.recheck_calls,
            "all_done": window.all_background_done,
            "visible": window.isVisible(),
        },
    )


def release_and_wait(ctx, role, timeout_ms=5000):
    if role == "loader":
        ctx["loader_release"].set()
        thread = ctx["loader"]
    else:
        ctx["worker_release"].set()
        thread = ctx["worker"]
    return wait_thread_stopped(thread, timeout_ms)


def cleanup(ctx):
    """释放并清理本测试对象；超时仍存活的线程保留引用，不 deleteLater。"""
    window = ctx.get("window")
    if window is None:
        return
    for key in ("loader_release", "worker_release"):
        event = ctx.get(key)
        if event is not None:
            event.set()
    for key in ("loader", "worker"):
        thread = ctx.get(key)
        try:
            if thread is not None and not thread.isFinished():
                try:
                    thread.wait(3000)
                except RuntimeError:
                    pass
        except RuntimeError:
            # 生产页面已在 join 成功后 deleteLater；C++ 对象失效不应再访问。
            pass
    try:
        pump_events(8)
    except Exception:
        pass

    safe = True
    for key in ("loader", "worker"):
        thread = ctx.get(key)
        try:
            if thread is not None and thread.isRunning():
                safe = False
        except RuntimeError:
            pass
    try:
        page = window.search
        if not page.is_background_idle():
            safe = False
    except Exception:
        safe = False

    try:
        window._warning_timer.stop()
    except Exception:
        pass

    if not safe:
        keep_alive.append(ctx)
        print("  DIAG cleanup deferred: live thread/window retained")
        return

    try:
        if window.isVisible():
            window.close()
            pump_events(6)
    except RuntimeError:
        pass
    try:
        window.deleteLater()
        pump_events(4)
    except RuntimeError:
        pass


def start_two_task_case():
    ctx = build_two_task_window()
    window = ctx["window"]
    factory = ctx["factory"]
    loader = ctx["loader"]
    worker = ctx["worker"]

    checks = []
    checks.append(ok("Loader 是真实 ChatListLoader 且已启动",
                     loader is not None and loader.isRunning(),
                     "loader=%s" % thread_summary(loader)))
    checks.append(ok("Worker 是真实 SearchWorker 且 started 信号已到",
                     ctx["worker_started"] and worker.isRunning(),
                     "worker=%s" % thread_summary(worker)))
    checks.append(ok("Loader 已进入真实数据源 list_message_chats 阻塞点",
                     ctx["loader_entered"].is_set()))
    checks.append(ok("Worker 已进入真实数据源 list_message_chats 阻塞点",
                     ctx["worker_entered"].is_set()))
    checks.append(ok("Factory create() 两次，分别来自后台线程",
                     factory.create_calls == 2
                     and len(factory.instances) == 2
                     and threading.get_ident() not in factory.create_thread_ids))
    checks.append(ok("Loader/Worker 数据源角色正确",
                     [ds.role for ds in factory.instances] == ["loader", "worker"]))
    checks.append(ok("两个线程同时在运行",
                     loader.isRunning() and worker.isRunning()))
    checks.append(ok("SearchPage 双记录均在册",
                     window.search._loader is loader
                     and window.search._worker is worker
                     and window.search._loader_meta is ctx["loader_meta"]
                     and window.search._worker_meta is ctx["worker_meta"]))
    evidence("two_task_setup",
             main_thread=threading.get_ident(),
             loader_thread=factory.instances[0].list_thread_id,
             worker_thread=factory.instances[1].list_thread_id,
             create_threads=factory.create_thread_ids,
             loader_running=loader.isRunning(),
             worker_running=worker.isRunning(),
             loader_reference=window.search._loader is loader,
             worker_reference=window.search._worker is worker)
    return ctx, checks


def defer_t59_cleanup(window, loader, loader_release, factory, reason, wait_result=None):
    """T59 清理失败时保留对象，不推进 Qt 事件、不关闭或销毁窗口。"""
    context = {
        "window": window,
        "loader": loader,
        "loader_release": loader_release,
        "factory": factory,
    }
    keep_alive.append(context)
    try:
        page_idle = window.search.is_background_idle()
    except Exception as exc:
        page_idle = "ERROR:%s:%s" % (type(exc).__name__, exc)
    print("  DIAG T59 cleanup deferred: reason=%s wait_result=%r loader=%s page_idle=%r"
          % (reason, wait_result, thread_summary(loader), page_idle))
    fail("T59 cleanup safety", reason)


# ============ T59 ============
def test_t59_no_close_request_state_notifications():
    print("\n[T59] 未请求关闭时的后台状态通知")
    loader_entered = threading.Event()
    loader_release = threading.Event()
    factory = ControlledFactory(loader_entered, loader_release)
    window = make_window(factory)
    loader = window.search._loader
    finished_counts = {"loader": 0}
    if loader is not None:
        attach_finished_counter("loader", loader, finished_counts)
    checks = []
    try:
        checks.append(ok("真实 Loader 已启动并进入阻塞点",
                         loader is not None and loader_entered.wait(3.0)
                         and loader.isRunning()))
        checks.append(ok("构造后未请求关闭", window._close_requested is False))
        checks.append(ok("构造后未批准关闭", window._close_approved is False))
        checks.append(ok("构造后无 closeEvent 记录", window.accepted_events == 0
                         and window.rejected_events == 0 and len(window.close_records) == 0))

        window.search.background_state_changed.emit()
        window.export.background_state_changed.emit()
        pump_events(10)

        checks.append(ok("SearchPage 信号未触发关闭重评估", window.recheck_calls == 0,
                         "recheck_calls=%d" % window.recheck_calls))
        checks.append(ok("ExportPage 信号未触发关闭重评估", window.recheck_calls == 0,
                         "recheck_calls=%d" % window.recheck_calls))
        checks.append(ok("无关闭批准排队", window._close_recheck_scheduled is False))
        checks.append(ok("未调用 closeEvent", len(window.close_records) == 0))
        checks.append(ok("窗口仍可见", window.isVisible()))
        checks.append(ok("_close_requested 仍为 False", window._close_requested is False))
        checks.append(ok("_close_approved 仍为 False", window._close_approved is False))
        checks.append(ok("无 accepted 关闭事件", window.accepted_events == 0))
        checks.append(ok("无 rejected 关闭事件", window.rejected_events == 0))
        if loader is not None:
            checks.append(ok("Loader 未因状态通知提前结束", finished_counts["loader"] == 0))
        evidence("T59_no_close",
                 recheck_calls=window.recheck_calls,
                 recheck_scheduled=window._close_recheck_scheduled,
                 close_records=len(window.close_records),
                 requested=window._close_requested,
                 approved=window._close_approved,
                 accepted=window.accepted_events,
                 rejected=window.rejected_events,
                 visible=window.isVisible(),
                 loader_running=loader.isRunning() if loader is not None else None)
    finally:
        loader_release.set()
        loader_wait_result = None
        proceed = True

        if loader is not None:
            try:
                loader_wait_result = wait_thread_stopped(loader, 5000)
            except Exception as exc:
                loader_wait_result = False
                print("  DIAG T59 loader wait exception: %s: %s"
                      % (type(exc).__name__, exc))
            if not loader_wait_result:
                defer_t59_cleanup(
                    window, loader, loader_release, factory,
                    "loader wait not confirmed", loader_wait_result)
                proceed = False

        if proceed:
            page_idle = pump_until(
                lambda: window.search.is_background_idle(),
                3000, "T59 loader cleanup")
            if not page_idle:
                defer_t59_cleanup(
                    window, loader, loader_release, factory,
                    "page join cleanup not confirmed", loader_wait_result)
                proceed = False

        if proceed:
            try:
                window._warning_timer.stop()
                close_ok = True
                if window.isVisible():
                    close_result = window.close()
                    pump_events(4)
                    close_ok = bool(close_result) and not window.isVisible()

                page_idle_final = bool(window.search.is_background_idle())
                all_done_final = bool(window.all_background_done)
                running = False
                for attr in ("_loader", "_worker"):
                    thread = getattr(window.search, attr, None)
                    if thread is not None:
                        try:
                            if thread.isRunning():
                                running = True
                        except RuntimeError:
                            running = True

                if not (close_ok and page_idle_final and all_done_final and not running):
                    defer_t59_cleanup(
                        window, loader, loader_release, factory,
                        "window close/cleanup not confirmed", loader_wait_result)
                    proceed = False
            except Exception as exc:
                defer_t59_cleanup(
                    window, loader, loader_release, factory,
                    "Qt cleanup exception: %s: %s" % (type(exc).__name__, exc),
                    loader_wait_result)
                proceed = False

        if proceed:
            window.deleteLater()
            pump_events(4)

        failed_checks = sum(1 for c in checks if not c)
        if failed_checks:
            print("  DIAG T59 failed checks: %d" % failed_checks)


# ============ T62 ============
def test_t62_close_with_both_running():
    print("\n[T62] Loader 和 Worker 同时运行时发起关闭")
    ctx = None
    checks = []
    try:
        ctx, checks = start_two_task_case()
        window = ctx["window"]
        loader = ctx["loader"]
        worker = ctx["worker"]
        loader_cancel = ctx["loader_cancel"]
        worker_cancel = ctx["worker_cancel"]

        close_ret = window.close()
        pump_events(6)
        checks.append(ok("首次 close() 返回 False（事件被拒绝）", close_ret is False,
                         "return=%r" % (close_ret,)))
        checks.append(ok("首次关闭确被拒绝", len(window.close_records) == 1
                         and window.close_records[0]["accepted"] is False))
        checks.append(ok("首次关闭后 _close_requested=True",
                         window._close_requested is True))
        checks.append(ok("首次关闭后 _close_approved=False",
                         window._close_approved is False))
        checks.append(ok("首次关闭后窗口仍可见", window.isVisible()))
        checks.append(ok("Loader 收到一次真实 cancel()", loader_cancel.calls == 1,
                         "calls=%d" % loader_cancel.calls))
        checks.append(ok("Worker 收到一次真实 cancel()", worker_cancel.calls == 1,
                         "calls=%d" % worker_cancel.calls))
        checks.append(ok("Loader 协作取消事件已置位", loader._cancel.is_set()))
        checks.append(ok("Worker 协作取消事件已置位", worker._cancel.is_set()))
        checks.append(ok("SearchPage 进入 CLOSING",
                         window.search._state == search_mod.CLOSING))
        checks.append(ok("SearchPage 双记录仍在册，未提前清理",
                         window.search._loader is loader and window.search._worker is worker))
        checks.append(ok("MainWindow 未提前批准关闭", window._close_approved is False
                         and window.accepted_events == 0))
        evidence("T62_first_close",
                 close_events=len(window.close_records),
                 rejected=window.rejected_events,
                 accepted=window.accepted_events,
                 loader_cancel_calls=loader_cancel.calls,
                 worker_cancel_calls=worker_cancel.calls,
                 loader_cancel_meta=ctx["loader_meta"]["cancel_sent"],
                 worker_cancel_meta=ctx["worker_meta"]["cancel_sent"],
                 page_state=window.search._state,
                 loader_reference=window.search._loader is loader,
                 worker_reference=window.search._worker is worker,
                 approved=window._close_approved)

        # 重复关闭请求不得重复 cancel。
        window.close()
        pump_events(4)
        checks.append(ok("重复 close() 后 Loader cancel 仍为 1", loader_cancel.calls == 1))
        checks.append(ok("重复 close() 后 Worker cancel 仍为 1", worker_cancel.calls == 1))
        checks.append(ok("重复 close() 后无 accepted 事件", window.accepted_events == 0))

        # 两个线程均被释放；先释放 Loader，确认 Worker 仍使页面非空闲。
        checks.append(ok("Loader 真实线程释放后 wait() 确认退出",
                         release_and_wait(ctx, "loader")))
        checks.append(ok("Worker 在 Loader 退出后仍运行", worker.isRunning()))
        checks.append(ok("Loader 退出后 SearchPage 仍非空闲",
                         not window.search.is_background_idle()))
        checks.append(ok("Loader 退出后 MainWindow 仍未批准关闭",
                         window._close_approved is False
                         and window.accepted_events == 0))
        checks.append(ok("Worker 真实线程释放后 wait() 确认退出",
                         release_and_wait(ctx, "worker")))
        checks.append(ok("两线程 join 清理完成且页面空闲",
                         wait_page_cleanup(window.search)))
        checks.append(ok("MainWindow 最终接受关闭", wait_final_close(window)))
        checks.append(ok("最终仅一次 accepted 关闭事件", window.accepted_events == 1,
                         "accepted=%d" % window.accepted_events))
        checks.append(ok("最终关闭后窗口不可见", not window.isVisible()))
        checks.append(ok("_close_approved 在最终 accept 后复位",
                         window._close_approved is False))
        checks.append(ok("Loader finished 信号恰好一次",
                         ctx["finished_counts"]["loader"] == 1,
                         "count=%d" % ctx["finished_counts"]["loader"]))
        checks.append(ok("Worker finished 信号恰好一次",
                         ctx["finished_counts"]["worker"] == 1,
                         "count=%d" % ctx["finished_counts"]["worker"]))
        checks.append(ok("Loader 数据源已在线程内关闭", ctx["factory"].instances[0].close_calls == 1))
        checks.append(ok("Worker 数据源已在线程内关闭", ctx["factory"].instances[1].close_calls == 1))
        evidence("T62_final",
                 accepted=window.accepted_events,
                 rejected=window.rejected_events,
                 close_records=len(window.close_records),
                 final_visible=window.isVisible(),
                 all_background_done=window.all_background_done,
                 page_idle=window.search.is_background_idle(),
                 loader_finished_count=ctx["finished_counts"]["loader"],
                 worker_finished_count=ctx["finished_counts"]["worker"],
                 loader_close_calls=ctx["factory"].instances[0].close_calls,
                 worker_close_calls=ctx["factory"].instances[1].close_calls,
                 approved_after=window._close_approved)
    finally:
        if ctx is not None:
            cleanup(ctx)
        failed_checks = sum(1 for c in checks if not c)
        if failed_checks:
            print("  DIAG T62 failed checks: %d" % failed_checks)


# ============ T63 ============
def test_t63_loader_finishes_first():
    print("\n[T63] Loader 先结束，Worker 后结束")
    ctx = None
    checks = []
    try:
        ctx, checks = start_two_task_case()
        window = ctx["window"]
        loader = ctx["loader"]
        worker = ctx["worker"]
        loader_counter = ctx["finished_counts"]
        worker_counter = ctx["finished_counts"]

        window.close()
        pump_events(6)
        checks.append(ok("首次关闭被拒绝且未批准",
                         window.rejected_events == 1
                         and window.accepted_events == 0
                         and window._close_approved is False))
        checks.append(ok("关闭请求后 Loader/Worker 取消各一次",
                         ctx["loader_cancel"].calls == 1
                         and ctx["worker_cancel"].calls == 1))

        checks.append(ok("Loader 释放后 wait() 确认退出",
                         release_and_wait(ctx, "loader")))
        checks.append(ok("Loader finished 信号到达", loader_counter["loader"] == 1))
        checks.append(ok("Loader join 清理完成、引用移除",
                         pump_until(lambda: window.search._loader is None, 3000,
                                    "T63 loader join")))
        checks.append(ok("Worker 仍真实运行", worker.isRunning()))
        checks.append(ok("Worker 仍在册", window.search._worker is worker))
        checks.append(ok("Worker 仍运行时 SearchPage 非空闲",
                         not window.search.is_background_idle()))
        checks.append(ok("Worker 仍运行时 all_background_done=False",
                         not window.all_background_done))
        checks.append(ok("Worker 仍运行时 MainWindow 不得批准关闭",
                         window._close_approved is False
                         and window.accepted_events == 0))
        checks.append(ok("Worker 仍运行时窗口仍可见", window.isVisible()))
        evidence("T63_loader_first",
                 loader_finished=loader_counter["loader"],
                 loader_reference_cleared=window.search._loader is None,
                 worker_running=worker.isRunning(),
                 worker_reference=window.search._worker is worker,
                 page_idle=window.search.is_background_idle(),
                 all_background_done=window.all_background_done,
                 accepted=window.accepted_events,
                 approved=window._close_approved,
                 visible=window.isVisible())

        checks.append(ok("Worker 释放后 wait() 确认退出",
                         release_and_wait(ctx, "worker")))
        checks.append(ok("Worker finished 信号到达", worker_counter["worker"] == 1))
        checks.append(ok("Worker join 清理完成、引用移除",
                         pump_until(lambda: window.search._worker is None, 3000,
                                    "T63 worker join")))
        checks.append(ok("最终 SearchPage 空闲", wait_page_cleanup(window.search)))
        checks.append(ok("最终 MainWindow 接受关闭", wait_final_close(window)))
        checks.append(ok("最终 accepted 关闭仅一次", window.accepted_events == 1,
                         "accepted=%d" % window.accepted_events))
        evidence("T63_final",
                 accepted=window.accepted_events,
                 rejected=window.rejected_events,
                 close_records=len(window.close_records),
                 loader_finished_count=ctx["finished_counts"]["loader"],
                 worker_finished_count=ctx["finished_counts"]["worker"],
                 page_idle=window.search.is_background_idle(),
                 all_background_done=window.all_background_done,
                 final_visible=window.isVisible())
    finally:
        if ctx is not None:
            cleanup(ctx)
        failed_checks = sum(1 for c in checks if not c)
        if failed_checks:
            print("  DIAG T63 failed checks: %d" % failed_checks)


# ============ T64 ============
def test_t64_worker_finishes_first():
    print("\n[T64] Worker 先结束，Loader 后结束")
    ctx = None
    checks = []
    try:
        ctx, checks = start_two_task_case()
        window = ctx["window"]
        loader = ctx["loader"]
        worker = ctx["worker"]
        loader_counter = ctx["finished_counts"]
        worker_counter = ctx["finished_counts"]

        window.close()
        pump_events(6)
        checks.append(ok("首次关闭被拒绝且未批准",
                         window.rejected_events == 1
                         and window.accepted_events == 0
                         and window._close_approved is False))
        checks.append(ok("关闭请求后 Loader/Worker 取消各一次",
                         ctx["loader_cancel"].calls == 1
                         and ctx["worker_cancel"].calls == 1))

        checks.append(ok("Worker 释放后 wait() 确认退出",
                         release_and_wait(ctx, "worker")))
        checks.append(ok("Worker finished 信号到达", worker_counter["worker"] == 1))
        checks.append(ok("Worker join 清理完成、引用移除",
                         pump_until(lambda: window.search._worker is None, 3000,
                                    "T64 worker join")))
        checks.append(ok("Loader 仍真实运行", loader.isRunning()))
        checks.append(ok("Loader 仍在册", window.search._loader is loader))
        checks.append(ok("Loader 仍运行时 SearchPage 非空闲",
                         not window.search.is_background_idle()))
        checks.append(ok("Loader 仍运行时 all_background_done=False",
                         not window.all_background_done))
        checks.append(ok("Loader 仍运行时 MainWindow 不得批准关闭",
                         window._close_approved is False
                         and window.accepted_events == 0))
        checks.append(ok("Loader 仍运行时窗口仍可见", window.isVisible()))
        evidence("T64_worker_first",
                 worker_finished=worker_counter["worker"],
                 worker_reference_cleared=window.search._worker is None,
                 loader_running=loader.isRunning(),
                 loader_reference=window.search._loader is loader,
                 page_idle=window.search.is_background_idle(),
                 all_background_done=window.all_background_done,
                 accepted=window.accepted_events,
                 approved=window._close_approved,
                 visible=window.isVisible())

        checks.append(ok("Loader 释放后 wait() 确认退出",
                         release_and_wait(ctx, "loader")))
        checks.append(ok("Loader finished 信号到达", loader_counter["loader"] == 1))
        checks.append(ok("Loader join 清理完成、引用移除",
                         pump_until(lambda: window.search._loader is None, 3000,
                                    "T64 loader join")))
        checks.append(ok("最终 SearchPage 空闲", wait_page_cleanup(window.search)))
        checks.append(ok("最终 MainWindow 接受关闭", wait_final_close(window)))
        checks.append(ok("最终 accepted 关闭仅一次", window.accepted_events == 1,
                         "accepted=%d" % window.accepted_events))
        evidence("T64_final",
                 accepted=window.accepted_events,
                 rejected=window.rejected_events,
                 close_records=len(window.close_records),
                 loader_finished_count=ctx["finished_counts"]["loader"],
                 worker_finished_count=ctx["finished_counts"]["worker"],
                 page_idle=window.search.is_background_idle(),
                 all_background_done=window.all_background_done,
                 final_visible=window.isVisible())
    finally:
        if ctx is not None:
            cleanup(ctx)
        failed_checks = sum(1 for c in checks if not c)
        if failed_checks:
            print("  DIAG T64 failed checks: %d" % failed_checks)


# ============ T65 ============
def test_t65_near_simultaneous_finish():
    print("\n[T65] 两个线程近乎同时结束")
    loader_entered = threading.Event()
    shared_release = threading.Event()
    worker_entered = threading.Event()
    factory = ControlledFactory(loader_entered, shared_release,
                                worker_entered, shared_release)
    window = make_window(factory)
    loader = window.search._loader
    finished_counts = {"loader": 0, "worker": 0}
    if loader is not None:
        attach_finished_counter("loader", loader, finished_counts)
    loader_entered.wait(3.0)
    loader_meta = window.search._loader_meta
    loader_cancel = CancelCounter(loader)
    worker, worker_meta, worker_started = start_worker(
        window.search, factory, finished_counts)
    worker_cancel = CancelCounter(worker)
    ctx = {
        "window": window,
        "factory": factory,
        "loader": loader,
        "loader_meta": loader_meta,
        "loader_cancel": loader_cancel,
        "finished_counts": finished_counts,
        "worker": worker,
        "worker_meta": worker_meta,
        "worker_cancel": worker_cancel,
        "worker_started": pump_until(lambda: worker_started.is_set(), 3000,
                                     "T65 worker started"),
        "loader_entered": loader_entered,
        "worker_entered": worker_entered,
        "loader_release": shared_release,
        "worker_release": shared_release,
    }
    checks = []
    try:
        checks.append(ok("真实 Loader 已启动并进入阻塞点",
                         loader is not None and loader_entered.is_set()
                         and loader.isRunning()))
        checks.append(ok("真实 Worker 已启动并进入阻塞点",
                         ctx["worker_started"] and worker_entered.wait(3.0)
                         and worker.isRunning()))
        checks.append(ok("共享 release Event 同时控制两个数据源",
                         factory.instances[0].release is shared_release
                         and factory.instances[1].release is shared_release))

        window.close()
        pump_events(6)
        checks.append(ok("首次关闭被拒绝且未批准",
                         window.rejected_events == 1
                         and window.accepted_events == 0
                         and window._close_approved is False))
        checks.append(ok("Loader/Worker 取消各一次",
                         loader_cancel.calls == 1 and worker_cancel.calls == 1))

        shared_release.set()
        loader_wait = wait_thread_stopped(loader, 5000, pump=False)
        worker_wait = wait_thread_stopped(worker, 5000, pump=False)
        pump_events(8)
        checks.append(ok("Loader wait() 确认退出", loader_wait))
        checks.append(ok("Worker wait() 确认退出", worker_wait))
        evidence("T65_both_released",
                 loader_wait=loader_wait,
                 worker_wait=worker_wait,
                 main_thread=threading.get_ident(),
                 loader_thread=factory.instances[0].list_thread_id,
                 worker_thread=factory.instances[1].list_thread_id,
                 loader_reference_cleared=window.search._loader is None,
                 worker_reference_cleared=window.search._worker is None,
                 page_idle=window.search.is_background_idle())
        checks.append(ok("Loader 完成 join 清理",
                         pump_until(lambda: window.search._loader is None, 3000,
                                    "T65 loader join")))
        checks.append(ok("Worker 完成 join 清理",
                         pump_until(lambda: window.search._worker is None, 3000,
                                    "T65 worker join")))
        checks.append(ok("两线程状态变化后页面空闲", wait_page_cleanup(window.search)))
        checks.append(ok("MainWindow 最终闭合", wait_final_close(window)))
        checks.append(ok("最终只批准一次关闭", window.accepted_events == 1,
                         "accepted=%d" % window.accepted_events))
        checks.append(ok("不存在重复 accepted close 事件",
                         len([r for r in window.close_records if r["accepted"]]) == 1))
        checks.append(ok("Loader finished 恰好一次",
                         ctx["finished_counts"]["loader"] == 1,
                         "count=%d" % ctx["finished_counts"]["loader"]))
        checks.append(ok("Worker finished 恰好一次",
                         ctx["finished_counts"]["worker"] == 1,
                         "count=%d" % ctx["finished_counts"]["worker"]))
        checks.append(ok("Loader/Worker 数据源均正常关闭",
                         factory.instances[0].close_calls == 1
                         and factory.instances[1].close_calls == 1))
        checks.append(ok("不存在线程尚未清理就关闭窗口",
                         window._close_approved is False
                         and window.accepted_events == 1))
        evidence("T65_final",
                 accepted=window.accepted_events,
                 rejected=window.rejected_events,
                 close_records=len(window.close_records),
                 loader_finished_count=ctx["finished_counts"]["loader"],
                 worker_finished_count=ctx["finished_counts"]["worker"],
                 page_idle=window.search.is_background_idle(),
                 all_background_done=window.all_background_done,
                 final_visible=window.isVisible(),
                 loader_close_calls=factory.instances[0].close_calls,
                 worker_close_calls=factory.instances[1].close_calls)
    finally:
        cleanup(ctx)
        failed_checks = sum(1 for c in checks if not c)
        if failed_checks:
            print("  DIAG T65 failed checks: %d" % failed_checks)


def main():
    print("E5-GAP-03 MainWindow 后台任务关闭协调补测")
    print("QT_QPA_PLATFORM=%s GUI_TEST_MODE=%s" % (
        os.environ.get("QT_QPA_PLATFORM"), os.environ.get("GUI_TEST_MODE")))
    tests = [
        ("T59", test_t59_no_close_request_state_notifications),
        ("T62", test_t62_close_with_both_running),
        ("T63", test_t63_loader_finishes_first),
        ("T64", test_t64_worker_finishes_first),
        ("T65", test_t65_near_simultaneous_finish),
    ]
    for label, func in tests:
        try:
            func()
        except Exception as exc:
            fail("%s 执行异常" % label, "%s: %s" % (type(exc).__name__, exc))
            import traceback
            traceback.print_exc()
    print("\nSUMMARY: %d passed, %d failed, %d skipped" % (passed, failed, skipped))
    print("KEEP_ALIVE=%d" % len(keep_alive))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
