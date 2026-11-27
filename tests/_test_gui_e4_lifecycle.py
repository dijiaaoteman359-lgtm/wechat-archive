# -*- coding: utf-8 -*-
"""E4 第二轮（R2）生命周期与多 Worker 关闭协调专项测试。

真实 QApplication + 真实 QThread.start()；通过受控 Worker / 工厂注入 / 方法替换
注入故障，生产执行路径（页面状态机、join 确认、MainWindow 协调）实际运行验证。

对应 R2 任务书 T1—T10：
- T1 启动异常后的 2 秒确认窗口（期限内保留 / 逾期清理 / 延迟启动不被提前销毁）
- T2 状态分类优先级（finished > running > started 冲突 unknown > never_started）
- T3 定时器隔离（过期回调不得操作新任务；Loader / Worker 分别绑定）
- T4 SearchPage 构造异常（先等初始 Loader 结束，再验证 Worker 构造失败复位）
- T5 SearchPage Loader + Worker 双任务联合取消与联合空闲判定
- T6 MainWindow 协调（导出先结束 / 搜索先结束两种顺序，批准仅一次）
- T7 关闭请求后的启动保护（Export / Search Worker / Loader 均拒绝新任务）
- T8 meta=None 的 Join 安全（wait(0) 未成功前不得清理引用）
- T9 真实关闭等待警告定时器（真实 timeout 出提示，后台完成后停止，不 terminate）
- T10 测试线程残留核查（真实启动线程逐个确认退出，替身分开管理）
"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"
import sys
import time
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QDate, QThread

import gui.pages.export_page as export_mod
import gui.pages.search_page as search_mod
import gui.main_window as main_mod
from gui.pages.export_page import ExportPage
from gui.pages.search_page import SearchPage
from gui.workers.export_worker import ExportWorker
from gui.workers.search_worker import SearchWorker
from gui.main_window import MainWindow, CLOSE_WAIT_WARNING_MS

app = QApplication.instance() or QApplication([])

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  OK  %s" % name)
    else:
        failed += 1
        print("  FAIL %s  %s" % (name, detail))


def drain(rounds=30, gap=0.05):
    for _ in range(rounds):
        app.processEvents()
        time.sleep(gap)
    app.processEvents()


def wait_idle(page, timeout=30):
    for _ in range(timeout * 10):
        app.processEvents()
        if page.is_background_idle():
            return True
        time.sleep(0.1)
    app.processEvents()
    return page.is_background_idle()


def wide_dates(page):
    page.start_date.setDate(QDate(2020, 1, 1))
    page.end_date.setDate(QDate(2030, 1, 1))


# ---- 受控后台任务 ----
class ControlledExportWorker(ExportWorker):
    """阻塞在 release 事件上的导出 Worker；entered 表示已进入 run()。"""

    def __init__(self, chats, formats, out_dir, entered, release, ended,
                 parent=None):
        super().__init__(chats, formats, out_dir, parent)
        self.entered = entered
        self.release = release
        self.ended = ended
        self.terminate_called = False

    def terminate(self):  # 监测替身：生产禁止 terminate；测试记录是否被误调用
        self.terminate_called = True

    def run(self):
        self.entered.set()
        self.release.wait(15)
        if self._cancel.is_set():
            self.cancelled.emit()
            self.ended.set()
            return
        self.finished_ok.emit({"done": 1, "skipped": 0})
        self.ended.set()


class LateJoinExportWorker(ControlledExportWorker):
    """先发业务完成信号，线程继续存活，直到 release 后才退出 run()。"""

    def run(self):
        self.entered.set()
        self.finished_ok.emit({"done": 1, "skipped": 0})
        self.release.wait(15)
        self.ended.set()


class SlowJoinExportWorker(ControlledExportWorker):
    """wait() 前两次返回 False，第三次才返回 True，模拟 join 延迟确认。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.wait_calls = 0

    def wait(self, timeout=0):
        self.wait_calls += 1
        return self.wait_calls >= 3


class JoinHoldExportWorker(ControlledExportWorker):
    """start() 先真正启动再抛异常；wait() 由 join_ok 标志控制，用于保持活动 join_timer。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.join_ok = False

    def wait(self, timeout=0):
        return self.join_ok

    def start(self):
        super().start()
        raise RuntimeError("boom after start")


class ControlledSearchWorker(SearchWorker):
    """阻塞在 release 事件上的搜索 Worker；不读取真实数据源。"""

    def __init__(self, entered, release, ended, parent=None):
        super().__init__("kw", None, data_source_factory=None, parent=parent)
        self.entered = entered
        self.release = release
        self.ended = ended
        self.terminate_called = False

    def terminate(self):
        self.terminate_called = True

    def run(self):
        self.entered.set()
        self.release.wait(15)
        if self._cancel.is_set():
            self.cancelled.emit()
            self.ended.set()
            return
        self.finished_ok.emit({"matched": 0, "scanned": 0, "partial": False})
        self.ended.set()


class StartRaiseWorker(ExportWorker):
    """start() 抛异常且从未真正启动（状态 C：确定未启动）。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.deleted = False

    def deleteLater(self):
        self.deleted = True

    def start(self):
        raise RuntimeError("start boom")


class StartRaiseButRunsWorker(ExportWorker):
    """先真正启动，再在 start() 中抛异常（状态 A：异常后实际运行）。"""

    entered = None
    release = None
    ended = None

    def start(self):
        super().start()
        raise RuntimeError("boom after start")

    def run(self):
        self.entered.set()
        self.release.wait(15)
        if self._cancel.is_set():
            self.cancelled.emit()
            self.ended.set()
            return
        self.finished_ok.emit({"done": 1, "skipped": 0})
        self.ended.set()


class UnknownStateWorker(ExportWorker):
    """状态属性全部不可靠（状态 D：不明）；start() 抛异常。"""

    def isRunning(self):
        return False

    def isFinished(self):
        return False

    def wait(self, timeout=0):
        return False

    def start(self):
        raise RuntimeError("unknown boom")


class LateJoinStub(QThread):
    """未真正启动的 Join 安全桩：wait 首次 False、之后 True；记录 deleteLater。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.wait_calls = 0
        self.deleted = False

    def cancel(self):
        pass

    def wait(self, timeout=0):
        self.wait_calls += 1
        return self.wait_calls >= 2

    def deleteLater(self):
        self.deleted = True
        super().deleteLater()


class WaitRaiseStub(QThread):
    """wait() 抛出非 RuntimeError 异常的 Join 安全桩；验证 Exception 兜底保护。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.deleted = False

    def cancel(self):
        pass

    def wait(self, timeout=0):
        raise ValueError("non-runtime join boom")

    def deleteLater(self):
        self.deleted = True
        super().deleteLater()


class RealBlockExportWorker(ExportWorker):
    """真实启动、run() 阻塞在 release 事件上的导出线程（用于 meta=None 真实 Join 测试）。"""

    def __init__(self, entered, release, ended, parent=None):
        super().__init__([("张三", 1)], ["txt"], "", parent)
        self.entered = entered
        self.release = release
        self.ended = ended

    def run(self):
        self.entered.set()
        self.release.wait(15)
        self.ended.set()


class RealBlockSearchThread(QThread):
    """真实启动、run() 阻塞在 release 事件上的搜索侧线程（meta=None 真实 Join 测试）。"""

    def __init__(self, entered, release, ended, parent=None):
        super().__init__(parent)
        self.entered = entered
        self.release = release
        self.ended = ended

    def cancel(self):
        pass

    def run(self):
        self.entered.set()
        self.release.wait(15)
        self.ended.set()


class DualStub(QThread):
    """双任务联合取消测试用受控线程（真实 QThread，run 阻塞在 release 事件）。"""

    def __init__(self, entered, release, ended, parent=None):
        super().__init__(parent)
        self.entered = entered
        self.release = release
        self.ended = ended
        self.cancel_count = 0

    def cancel(self):
        self.cancel_count += 1

    def run(self):
        self.entered.set()
        self.release.wait(15)
        self.ended.set()


class BlockingLoaderDS:
    """在 list_message_chats 上阻塞，供 Loader 受控关闭测试。"""

    def __init__(self, entered, release):
        self.entered = entered
        self.release = release

    def list_message_chats(self):
        self.entered.set()
        self.release.wait(15)
        return []

    def get_messages(self, user, limit=1000, offset=0):
        return []

    def close(self):
        pass


class BlockingLoaderFactory:
    def __init__(self, entered, release):
        self._entered = entered
        self._release = release

    def create(self):
        return BlockingLoaderDS(self._entered, self._release)


class EmptyDS:
    def list_message_chats(self):
        return []

    def get_messages(self, user, limit=1000, offset=0):
        return []

    def close(self):
        pass


class EmptyFactory:
    def create(self):
        return EmptyDS()


_alive = []
# 真实启动过的 QThread 单独登记；未启动桩 / UNKNOWN 替身不进入此列表。
real_threads = []


def track_thread(thread):
    if thread is not None and thread not in real_threads:
        real_threads.append(thread)
    return thread


def _register_widget_threads(widget):
    """登记页面 / 窗口自动启动的 Loader；MainWindow 取其 SearchPage 的 Loader。"""
    loader = getattr(widget, "_loader", None)
    if loader is not None:
        track_thread(loader)
    inner = getattr(widget, "search", None)
    if inner is not None:
        inner_loader = getattr(inner, "_loader", None)
        if inner_loader is not None:
            track_thread(inner_loader)


def track(widget):
    _alive.append(widget)
    _register_widget_threads(widget)
    return widget


def make_export_page():
    page = track(ExportPage())
    page._selected_names = {"张三"}
    page.fmt_checks["txt"].setChecked(True)
    import tempfile
    page.out_dir_edit.setText(tempfile.gettempdir())
    return page


def release_join(worker, ended, timeout=15):
    worker.release.set()
    ok = False
    try:
        ok = worker.wait(timeout * 1000)
    except RuntimeError:
        ok = False
    drain(5)
    return ok and ended.is_set()


# ============ T1 启动异常后的确认窗口 ============
def test_t1_start_confirm_window():
    print("\n[T1] 启动异常确认窗口：期限内保留 / 逾期清理 / 延迟启动不被销毁")
    orig_ms = export_mod.START_CONFIRM_MS
    orig = export_mod.ExportWorker
    try:
        # 缩短测试内确认期限（不改生产默认 2000ms）。
        export_mod.START_CONFIRM_MS = 200

        # 阶段一：start 抛异常且确定未启动；期限内引用 / meta 保留，不得 deleteLater。
        page = make_export_page()
        export_mod.ExportWorker = StartRaiseWorker
        page._start()
        drain(2, 0.03)
        check("期限内 Worker 引用保留", page._worker is not None)
        check("期限内 meta 保留", page._worker_meta is not None)
        check("期限内页面非空闲", not page.is_background_idle())
        check("期限内未 deleteLater", not page._worker.deleted)

        # 阶段二：超过确认期限且联合证据仍成立，才允许清理。
        drain(14, 0.05)
        check("逾期后未启动 Worker 被清理", page._worker is None)
        check("逾期后 cleanup 复位", page._cleanup_pending is False)
        check("逾期后页面空闲", page.is_background_idle())

        # 延迟启动场景：start() 抛异常，但线程在窗口内进入运行，不得提前销毁。
        entered, release, ended = threading.Event(), threading.Event(), threading.Event()

        def raise_but_run(*a, **k):
            w = StartRaiseButRunsWorker(*a, **k)
            w.entered = entered
            w.release = release
            w.ended = ended
            return w

        page2 = make_export_page()
        export_mod.ExportWorker = raise_but_run
        page2._start()
        drain(2, 0.03)
        check("延迟启动：窗口内引用保留", page2._worker is not None)
        check("延迟启动：窗口内非空闲", not page2.is_background_idle())
        check("延迟启动：线程确实进入运行", entered.wait(3))
        track_thread(page2._worker)
        release_join(page2._worker, ended)
        check("延迟启动：结束后引用清理", page2._worker is None)
        check("延迟启动：结束后空闲", wait_idle(page2))
    finally:
        export_mod.ExportWorker = orig
        export_mod.START_CONFIRM_MS = orig_ms


# ============ T2 状态分类优先级 ============
def test_t2_classify_priority():
    print("\n[T2] 状态分类优先级（finished > running > started 冲突 unknown）")

    def cases(page, tag):
        # started=True 且 finished=True → finished（完成优先于运行）。
        meta = page._new_meta()
        meta["started"] = True
        meta["finished"] = True
        st = {"running": False, "finished": True, "wait0": True}
        check("%s started+finished 判 finished" % tag,
              page._classify_start(meta, st) == "finished")

        # started=True、running=False、finished=False → unknown（不得判 running/never_started）。
        meta = page._new_meta()
        meta["started"] = True
        st = {"running": False, "finished": False, "wait0": False}
        check("%s started 冲突归 unknown" % tag,
              page._classify_start(meta, st) == "unknown")

        # 状态查询异常 / 证据不完整 → unknown，不得据此清理。
        meta = page._new_meta()
        st = {"running": None, "finished": None, "wait0": None, "error": RuntimeError("x")}
        check("%s 状态异常归 unknown" % tag,
              page._classify_start(meta, st) == "unknown")

        # finished 信号到达后不得再按 running 处理。
        meta = page._new_meta()
        meta["finished"] = True
        st = {"running": True, "finished": True, "wait0": True}
        check("%s finished 优先于 running" % tag,
              page._classify_start(meta, st) == "finished")

        # 未启动联合证据（未过期限的期限约束在 tick 中执行，分类层只给 never_started）。
        meta = page._new_meta()
        st = {"running": False, "finished": False, "wait0": True}
        check("%s 联合证据判 never_started" % tag,
              page._classify_start(meta, st) == "never_started")

    cases(make_export_page(), "ExportPage")
    s_page = track(SearchPage(data_source_factory=EmptyFactory()))
    drain(10)
    cases(s_page, "SearchPage")


# ============ T3 定时器隔离 ============
def test_t3_timer_isolation_export():
    print("\n[T3] ExportPage start/join 定时器绑定任务，过期回调不影响新任务")
    entered, release, ended = threading.Event(), threading.Event(), threading.Event()
    page = make_export_page()
    orig = export_mod.ExportWorker

    def make_slow(*a, **k):
        return JoinHoldExportWorker(*a, entered=entered, release=release,
                                    ended=ended, **k)

    old_worker = old_meta = None
    try:
        export_mod.ExportWorker = make_slow
        page._start()
        check("旧任务已创建", page._worker is not None)
        entered.wait(3)
        track_thread(page._worker)
        old_worker, old_meta = page._worker, page._worker_meta
        old_start_timer = old_meta["start_timer"]
        check("旧任务 start_timer 已启动",
              old_start_timer is not None and old_start_timer.isActive())

        # 让旧线程 run() 返回；wait() 人为 False，进入 join 轮询，确认 join_timer 活动。
        release.set()
        drain(10)
        check("旧任务进入 Join 轮询后引用保留", page._worker is old_worker)
        check("旧任务 join_timer 已启动",
              old_meta["join_timer"] is not None and old_meta["join_timer"].isActive())

        # 放行 wait 确认，旧任务完成 Join 与清理。
        old_worker.join_ok = True
        drain(30, 0.05)
        check("旧任务结束后引用清理", page._worker is None)
        check("旧任务 start_timer 已停", old_meta["start_timer"] is None)
        check("旧任务 join_timer 已停", old_meta["join_timer"] is None)

        # 启动新任务
        e2, r2, d2 = threading.Event(), threading.Event(), threading.Event()
        export_mod.ExportWorker = lambda *a, **k: ControlledExportWorker(
            *a, entered=e2, release=r2, ended=d2, **k)
        page._start()
        check("新任务已创建", page._worker is not None)
        new_worker, new_meta = page._worker, page._worker_meta
        track_thread(new_worker)
        check("新任务引用与旧记录不同", new_worker is not old_worker)

        # 模拟旧任务 start / join 回调迟到：身份校验必须识别过期，不操作新任务。
        old_state_before = new_meta["start_state"]
        page._start_confirm_tick(old_worker, old_meta)
        page._join_tick(old_worker, old_meta)
        check("过期回调后新任务引用未被替换", page._worker is new_worker)
        check("过期回调后新任务 meta 未被替换", page._worker_meta is new_meta)
        check("过期回调未改动新任务 meta 状态",
              new_meta["start_state"] == old_state_before)

        release_join(new_worker, d2)
        check("新任务结束后空闲", wait_idle(page))
    finally:
        release.set()
        export_mod.ExportWorker = orig


def test_t3_timer_isolation_search():
    print("\n[T3] SearchPage Loader / Worker 的 start/join 定时器分别绑定，互不交叉")
    page = track(SearchPage(data_source_factory=EmptyFactory()))
    drain(10)

    # Worker 侧：注入旧 Worker 记录并触发启动确认定时器。
    old_w = LateJoinStub()
    old_w_meta = page._new_meta()
    old_w_meta["start_deadline"] = time.monotonic() + 2.0
    page._worker = old_w
    page._worker_meta = old_w_meta
    page._handle_start_exception("worker", old_w, old_w_meta, RuntimeError("boom"))
    check("Worker 旧 start_timer 已启动",
          old_w_meta["start_timer"] is not None and old_w_meta["start_timer"].isActive())

    # Loader 侧：注入旧 Loader 记录并触发启动确认定时器。
    old_l = LateJoinStub()
    old_l_meta = page._new_meta()
    old_l_meta["start_deadline"] = time.monotonic() + 2.0
    page._loader = old_l
    page._loader_meta = old_l_meta
    page._handle_start_exception("loader", old_l, old_l_meta, RuntimeError("boom"))
    check("Loader 旧 start_timer 已启动",
          old_l_meta["start_timer"] is not None and old_l_meta["start_timer"].isActive())

    # 再为两侧各建立一个活动的 join_timer 记录，覆盖 Join 回调隔离。
    old_jw = LateJoinStub()
    old_jw_meta = page._new_meta()
    page._worker, page._worker_meta = old_jw, old_jw_meta
    page._begin_join("worker", old_jw, old_jw_meta)
    check("Worker 旧 join_timer 已启动",
          old_jw_meta["join_timer"] is not None and old_jw_meta["join_timer"].isActive())

    old_jl = LateJoinStub()
    old_jl_meta = page._new_meta()
    page._loader, page._loader_meta = old_jl, old_jl_meta
    page._begin_join("loader", old_jl, old_jl_meta)
    check("Loader 旧 join_timer 已启动",
          old_jl_meta["join_timer"] is not None and old_jl_meta["join_timer"].isActive())

    # 替换为新记录（模拟旧任务已被新任务接替）。
    new_w = LateJoinStub()
    new_w_meta = page._new_meta()
    new_l = LateJoinStub()
    new_l_meta = page._new_meta()
    page._worker, page._worker_meta = new_w, new_w_meta
    page._loader, page._loader_meta = new_l, new_l_meta

    # 旧 start / join 回调迟到：必须识别过期并自停，不得操作新记录。
    page._start_confirm_tick("worker", old_w, old_w_meta)
    page._start_confirm_tick("loader", old_l, old_l_meta)
    page._join_tick("worker", old_jw, old_jw_meta)
    page._join_tick("loader", old_jl, old_jl_meta)
    check("Worker 过期回调未替换新 Worker", page._worker is new_w)
    check("Worker 过期回调未替换新 Worker meta", page._worker_meta is new_w_meta)
    check("Loader 过期回调未替换新 Loader", page._loader is new_l)
    check("Loader 过期回调未替换新 Loader meta", page._loader_meta is new_l_meta)
    check("Worker 旧 join_timer 已随过期回调停止",
          old_jw_meta["join_timer"] is None)
    check("Loader 旧 join_timer 已随过期回调停止",
          old_jl_meta["join_timer"] is None)

    # 收尾：清除测试桩引用，避免干扰后续 idle 判断。
    page._worker = None
    page._worker_meta = None
    page._loader = None
    page._loader_meta = None
    drain(3)


# ============ T4 SearchPage 构造异常 ============
def test_t4_search_worker_ctor_exception():
    print("\n[T4] SearchWorker 构造异常：先等初始 Loader 结束，再验证 Worker 复位")
    l_entered, l_release = threading.Event(), threading.Event()
    page = track(SearchPage(data_source_factory=BlockingLoaderFactory(l_entered, l_release)))
    check("初始 Loader 已进入", l_entered.wait(3))
    l_release.set()
    drain(15)
    check("初始 Loader 已清理", page._loader is None)

    called = threading.Event()

    def ctor_fail(*a, **k):
        called.set()
        raise RuntimeError("ctor boom")

    orig_s = search_mod.SearchWorker
    try:
        search_mod.SearchWorker = ctor_fail
        page.kw_edit.setText("明天")
        wide_dates(page)
        page._start()
        check("构造函数确实被调用", called.is_set())
        check("构造失败后无 Worker 引用", page._worker is None)
        check("构造失败后 cleanup 复位", page._cleanup_pending is False)
        check("构造失败后页面空闲", page.is_background_idle())
    finally:
        search_mod.SearchWorker = orig_s


# ============ T5 双任务联合取消 ============
def test_t5_dual_joint_cancel():
    print("\n[T5] SearchPage Loader + Worker 同时在册，联合取消 / 联合空闲")
    l_entered, l_release, l_ended = threading.Event(), threading.Event(), threading.Event()
    w_entered, w_release, w_ended = threading.Event(), threading.Event(), threading.Event()

    page = track(SearchPage(data_source_factory=EmptyFactory()))
    drain(10)

    loader = DualStub(l_entered, l_release, l_ended)
    worker = DualStub(w_entered, w_release, w_ended)
    loader.finished.connect(page._on_loader_finished)
    worker.finished.connect(page._on_thread_finished)
    page._loader = loader
    page._loader_meta = page._new_meta()
    page._loader_meta["start_state"] = "running"
    page._worker = worker
    page._worker_meta = page._new_meta()
    page._worker_meta["start_state"] = "running"
    track_thread(loader)
    track_thread(worker)
    loader.start()
    worker.start()
    check("Loader 已进入", l_entered.wait(3))
    check("Worker 已进入", w_entered.wait(3))

    idle = page.request_close()
    check("双任务活动时关闭返回 False", idle is False)
    check("Loader 取消 1 次", loader.cancel_count == 1)
    check("Worker 取消 1 次", worker.cancel_count == 1)
    check("关闭后进入 CLOSING", page._state == search_mod.CLOSING)
    check("双任务活动时页面非空闲", not page.is_background_idle())

    # 重复关闭请求不增加取消次数。
    page.request_close()
    check("重复关闭 Loader 取消仍 1 次", loader.cancel_count == 1)
    check("重复关闭 Worker 取消仍 1 次", worker.cancel_count == 1)

    # Loader 先结束，Worker 仍活动 → 非空闲。
    l_release.set()
    drain(15)
    check("Loader 结束后引用清理", page._loader is None)
    check("Worker 仍活动时页面非空闲", not page.is_background_idle())

    # Worker 再结束 → 页面才空闲。
    w_release.set()
    drain(15)
    check("Worker 结束后引用清理", page._worker is None)
    check("双任务结束后页面空闲", wait_idle(page))


# ============ T6 MainWindow 协调 ============
def _run_coordination(reverse_order, tag):
    e_entered, e_release, e_ended = threading.Event(), threading.Event(), threading.Event()
    s_entered, s_release, s_ended = threading.Event(), threading.Event(), threading.Event()
    l_entered, l_release = threading.Event(), threading.Event()
    win = track(MainWindow(factory=BlockingLoaderFactory(l_entered, l_release)))
    l_entered.wait(3)
    l_release.set()
    drain(15)

    orig_e = export_mod.ExportWorker
    orig_s = search_mod.SearchWorker

    def make_e(*a, **k):
        return ControlledExportWorker(*a, entered=e_entered, release=e_release,
                                      ended=e_ended, **k)

    def make_s(*a, **k):
        return ControlledSearchWorker(s_entered, s_release, s_ended)

    closed = []
    orig_close = win.closeEvent

    def recorder(event):
        orig_close(event)
        if event.isAccepted():
            closed.append(True)

    try:
        export_mod.ExportWorker = make_e
        search_mod.SearchWorker = make_s
        win.export._selected_names = {"张三"}
        win.export.fmt_checks["txt"].setChecked(True)
        import tempfile
        win.export.out_dir_edit.setText(tempfile.gettempdir())
        win.export._start()
        win.search.kw_edit.setText("明天")
        wide_dates(win.search)
        win.search._start()
        check("%s 导出 Worker 已进 run" % tag, e_entered.wait(3))
        check("%s 搜索 Worker 已进 run" % tag, s_entered.wait(3))
        check("%s 导出引用存在" % tag, win.export._worker is not None)
        check("%s 搜索引用存在" % tag, win.search._worker is not None)
        track_thread(win.export._worker)
        track_thread(win.search._worker)

        win.closeEvent = recorder
        win.close()
        drain(3)
        check("%s 双任务活动时窗口被拦截" % tag, len(closed) == 0)

        if reverse_order:
            s_release.set()
            drain(10)
            check("%s 搜索先结束、导出活动时仍未完成" % tag, not win.all_background_done)
            check("%s 搜索先结束窗口仍拦截" % tag, len(closed) == 0)
            e_release.set()
        else:
            e_release.set()
            drain(10)
            check("%s 导出先结束、搜索活动时仍未完成" % tag, not win.all_background_done)
            check("%s 导出先结束窗口仍拦截" % tag, len(closed) == 0)
            s_release.set()

        drain(20)
        check("%s 双任务结束后 all_done" % tag, win.all_background_done)
        check("%s 最终关闭批准一次" % tag, len(closed) == 1, "closed=%d" % len(closed))
    finally:
        e_release.set()
        s_release.set()
        export_mod.ExportWorker = orig_e
        search_mod.SearchWorker = orig_s
        win.closeEvent = orig_close


def test_t6_main_window_coordination():
    print("\n[T6] MainWindow 协调：两种完成顺序，批准仅一次")
    _run_coordination(False, "导出先结束")
    _run_coordination(True, "搜索先结束")


# ============ T7 关闭后的启动保护 ============
def test_t7_close_start_protection():
    print("\n[T7] 关闭请求后拒绝新任务（已有真实 Worker / Loader，身份不变）")
    # ExportPage：先建立真实受控 Worker，再请求关闭。
    e_entered, e_release, e_ended = threading.Event(), threading.Event(), threading.Event()
    page = make_export_page()
    orig_e = export_mod.ExportWorker

    def make_e(*a, **k):
        return ControlledExportWorker(*a, entered=e_entered, release=e_release,
                                      ended=e_ended, **k)

    try:
        export_mod.ExportWorker = make_e
        page._start()
        e_entered.wait(3)
        track_thread(page._worker)
        old_worker, old_meta = page._worker, page._worker_meta
        check("Export 旧 Worker 已在册", old_worker is not None)

        page.request_close()
        check("Export 关闭标记已置位", page._pending_close is True)
        page._start()
        check("Export 关闭后未创建新线程", page._worker is old_worker)
        check("Export 旧 Worker meta 身份不变", page._worker_meta is old_meta)
        check("Export 关闭标记仍有效", page._pending_close is True)
    finally:
        e_release.set()
        export_mod.ExportWorker = orig_e
        drain(10)

    # SearchPage（Worker）：先建立真实受控 Worker，再请求关闭。
    w_entered, w_release, w_ended = threading.Event(), threading.Event(), threading.Event()
    s_page = track(SearchPage(data_source_factory=EmptyFactory()))
    drain(10)
    orig_s = search_mod.SearchWorker

    def make_s(*a, **k):
        return ControlledSearchWorker(w_entered, w_release, w_ended)

    try:
        search_mod.SearchWorker = make_s
        s_page.kw_edit.setText("明天")
        wide_dates(s_page)
        s_page._start()
        w_entered.wait(3)
        track_thread(s_page._worker)
        old_w, old_w_meta = s_page._worker, s_page._worker_meta
        check("Search 旧 Worker 已在册", old_w is not None)

        s_page.request_close()
        check("Search 关闭标记已置位", s_page._pending_close is True)
        s_page._start()
        check("Search 关闭后未创建新 Worker", s_page._worker is old_w)
        check("Search 旧 Worker meta 身份不变", s_page._worker_meta is old_w_meta)
        check("Search 关闭标记仍有效", s_page._pending_close is True)
    finally:
        w_release.set()
        search_mod.SearchWorker = orig_s
        drain(10)

    # SearchPage Loader 入口：先建立真实阻塞 Loader，再请求关闭。
    l_entered, l_release = threading.Event(), threading.Event()
    s_page2 = track(SearchPage(data_source_factory=BlockingLoaderFactory(l_entered, l_release)))
    l_entered.wait(3)
    old_l, old_l_meta = s_page2._loader, s_page2._loader_meta
    check("Search 旧 Loader 已在册", old_l is not None)

    s_page2.request_close()
    check("Search Loader 关闭标记已置位", s_page2._pending_close is True)
    s_page2._start_loader()
    check("Search 关闭后未创建新 Loader", s_page2._loader is old_l)
    check("Search 旧 Loader meta 身份不变", s_page2._loader_meta is old_l_meta)
    check("Search Loader 关闭标记仍有效", s_page2._pending_close is True)
    l_release.set()
    drain(10)


# ============ T8 meta=None 的 Join 安全 ============
def test_t8_meta_none_join_safety():
    print("\n[T8] meta=None 时也必须 wait(0) 成功后才清理引用（桩 + 真实线程）")

    # ---- 桩分支：wait 首次 False、之后 True ----
    # ExportPage
    page = make_export_page()
    stub = LateJoinStub()
    page._worker = stub
    page._worker_meta = None
    page._cleanup_pending = True
    page._begin_join(stub, None)
    app.processEvents()
    check("Export 桩 meta=None 首次 wait 失败后引用保留", page._worker is stub)
    check("Export 桩 meta=None 未 deleteLater", not stub.deleted)
    check("Export 桩 meta=None 未伪造 join_confirmed",
          page._worker_meta is not None and page._worker_meta["join_confirmed"] is False)
    drain(20, 0.05)
    check("Export 桩 wait 成功后引用清理", page._worker is None)
    check("Export 桩 wait 成功后空闲", wait_idle(page))

    # SearchPage（Worker 记录）
    s_page = track(SearchPage(data_source_factory=EmptyFactory()))
    drain(10)
    stub2 = LateJoinStub()
    s_page._worker = stub2
    s_page._worker_meta = None
    s_page._cleanup_pending = True
    s_page._begin_join("worker", stub2, None)
    app.processEvents()
    check("Search 桩 meta=None 首次 wait 失败后引用保留", s_page._worker is stub2)
    check("Search 桩 meta=None 未 deleteLater", not stub2.deleted)
    drain(20, 0.05)
    check("Search 桩 wait 成功后引用清理", s_page._worker is None)
    check("Search 桩 wait 成功后空闲", wait_idle(s_page))

    # ---- 真实线程分支：run() 阻塞在 release Event，meta=None ----
    # ExportPage 真实线程。
    e_entered, e_release, e_ended = threading.Event(), threading.Event(), threading.Event()
    page2 = make_export_page()
    real_e = RealBlockExportWorker(e_entered, e_release, e_ended)
    track_thread(real_e)
    page2._worker = real_e
    page2._worker_meta = None
    page2._cleanup_pending = True
    real_e.start()
    e_entered.wait(3)
    page2._begin_join(real_e, None)
    app.processEvents()
    check("Export 真实线程 meta=None 阻塞时引用保留", page2._worker is real_e)
    check("Export 真实线程未 deleteLater", not real_e.isFinished() or page2._worker is real_e)
    check("Export 真实线程未伪造 join_confirmed",
          page2._worker_meta is not None and page2._worker_meta["join_confirmed"] is False)
    check("Export 真实线程未退出前页面非空闲", not page2.is_background_idle())
    e_release.set()
    drain(20)
    check("Export 真实线程退出后引用清理", page2._worker is None)
    check("Export 真实线程退出后空闲", wait_idle(page2))

    # SearchPage 真实线程（Worker 记录）。
    s_entered, s_release, s_ended = threading.Event(), threading.Event(), threading.Event()
    s_page2 = track(SearchPage(data_source_factory=EmptyFactory()))
    drain(10)
    real_s = RealBlockSearchThread(s_entered, s_release, s_ended)
    track_thread(real_s)
    s_page2._worker = real_s
    s_page2._worker_meta = None
    s_page2._cleanup_pending = True
    real_s.start()
    s_entered.wait(3)
    s_page2._begin_join("worker", real_s, None)
    app.processEvents()
    check("Search 真实线程 meta=None 阻塞时引用保留", s_page2._worker is real_s)
    check("Search 真实线程未伪造 join_confirmed",
          s_page2._worker_meta is not None and s_page2._worker_meta["join_confirmed"] is False)
    check("Search 真实线程未退出前页面非空闲", not s_page2.is_background_idle())
    s_release.set()
    drain(20)
    check("Search 真实线程退出后引用清理", s_page2._worker is None)
    check("Search 真实线程退出后空闲", wait_idle(s_page2))

    # ---- wait 抛出非 RuntimeError 异常：同样保留引用，不清理 ----
    page3 = make_export_page()
    raise_stub = WaitRaiseStub()
    page3._worker = raise_stub
    page3._worker_meta = None
    page3._cleanup_pending = True
    page3._begin_join(raise_stub, None)
    app.processEvents()
    check("wait 抛 ValueError 后引用保留", page3._worker is raise_stub)
    check("wait 抛 ValueError 后未 deleteLater", not raise_stub.deleted)
    check("wait 抛 ValueError 后未伪造 join_confirmed",
          page3._worker_meta is not None and page3._worker_meta["join_confirmed"] is False)
    # 收尾：清除该桩记录，避免干扰后续 idle 判断。
    page3._worker = None
    page3._worker_meta = None
    page3._cleanup_pending = False
    drain(3)


# ============ T9 真实警告定时器 ============
def test_t9_warning_timer_real():
    print("\n[T9] 忙碌关闭：真实警告定时器出提示，后台完成后停止，不 terminate")
    e_entered, e_release, e_ended = threading.Event(), threading.Event(), threading.Event()
    win = track(MainWindow())
    drain(10)

    orig_ms = main_mod.CLOSE_WAIT_WARNING_MS
    orig_e = export_mod.ExportWorker

    def make_e(*a, **k):
        return ControlledExportWorker(*a, entered=e_entered, release=e_release,
                                      ended=e_ended, **k)

    closed = []
    orig_close = win.closeEvent

    def recorder(event):
        orig_close(event)
        if event.isAccepted():
            closed.append(True)

    try:
        # 测试内缩短警告时长；生产默认 10000ms 不变。
        main_mod.CLOSE_WAIT_WARNING_MS = 300
        export_mod.ExportWorker = make_e
        win.export._selected_names = {"张三"}
        win.export.fmt_checks["txt"].setChecked(True)
        import tempfile
        win.export.out_dir_edit.setText(tempfile.gettempdir())
        win.export._start()
        e_entered.wait(3)
        track_thread(win.export._worker)

        win.closeEvent = recorder
        win.close()
        drain(3)
        check("忙碌时关闭被拦截", len(closed) == 0)
        check("忙碌时 Worker 引用保留", win.export._worker is not None)
        check("警告定时器真实启动", win._warning_timer.isActive())

        # 等待真实 timeout 触发状态栏提示。
        saw_warning = False
        for _ in range(30):
            app.processEvents()
            if "收尾" in win.statusBar().currentMessage():
                saw_warning = True
                break
            time.sleep(0.1)
        check("状态栏出现真实等待提示", saw_warning)
        check("未调用 terminate", not win.export._worker.terminate_called)

        e_release.set()
        drain(20)
        check("Worker 结束后 all_done", win.all_background_done)
        check("后台完成后警告定时器已停止", not win._warning_timer.isActive())
        check("后续正常关闭被批准一次", len(closed) == 1, "closed=%d" % len(closed))
    finally:
        e_release.set()
        main_mod.CLOSE_WAIT_WARNING_MS = orig_ms
        export_mod.ExportWorker = orig_e
        win.closeEvent = orig_close


# ============ 既有场景：业务完成与线程完成分离 ============
def test_business_done_before_thread_end():
    print("\n[补充] 业务完成信号不等于线程结束")
    entered, release, ended = threading.Event(), threading.Event(), threading.Event()
    page = make_export_page()
    orig = export_mod.ExportWorker
    export_mod.ExportWorker = lambda *a, **k: LateJoinExportWorker(
        *a, entered=entered, release=release, ended=ended, **k)
    try:
        page._start()
        entered.wait(3)
        drain(10)
        check("业务完成后 Worker 引用仍保留", page._worker is not None)
        check("业务完成后页面仍非空闲", not page.is_background_idle())
        track_thread(page._worker)
        release_join(page._worker, ended)
        check("线程结束后引用清理", page._worker is None)
        check("线程结束后空闲", wait_idle(page))
    finally:
        export_mod.ExportWorker = orig


# ============ 既有场景：wait 延迟确认 ============
def test_delayed_join():
    print("\n[补充] finished 后 wait 延迟确认")
    entered, release, ended = threading.Event(), threading.Event(), threading.Event()
    page = make_export_page()
    orig = export_mod.ExportWorker

    def make_slow(*a, **k):
        return SlowJoinExportWorker(*a, entered=entered, release=release,
                                    ended=ended, **k)

    export_mod.ExportWorker = make_slow
    try:
        page._start()
        entered.wait(3)
        track_thread(page._worker)
        release.set()
        app.processEvents()
        check("join 延迟期间 Worker 引用保留", page._worker is not None)
        check("join 延迟期间非空闲", not page.is_background_idle())
        drain(30, 0.1)
        check("wait 成功后引用清理", page._worker is None)
        check("wait 成功后空闲", wait_idle(page))
    finally:
        release.set()
        export_mod.ExportWorker = orig


# ============ 既有场景：启动准备异常安全复位 ============
def test_prepare_exception():
    print("\n[补充] Worker 创建 / 准备异常安全复位")

    def ctor_fail(*a, **k):
        raise RuntimeError("ctor boom")

    page = make_export_page()
    orig = export_mod.ExportWorker
    export_mod.ExportWorker = ctor_fail
    try:
        page._start()
        drain(5)
        check("构造失败后无 Worker 引用", page._worker is None)
        check("构造失败后 cleanup 复位", page._cleanup_pending is False)
        check("构造失败后开始按钮恢复", page.start_btn.isEnabled())
        check("构造失败后页面空闲", page.is_background_idle())
    finally:
        export_mod.ExportWorker = orig

    class _RaisingSignal:
        def connect(self, *a, **k):
            raise RuntimeError("connect boom")

    class ConnectFailStub:
        progress = _RaisingSignal()
        log = _RaisingSignal()
        finished_ok = _RaisingSignal()
        failed = _RaisingSignal()
        cancelled = _RaisingSignal()
        finished = _RaisingSignal()
        started = _RaisingSignal()

        def deleteLater(self):
            pass

    page = make_export_page()
    export_mod.ExportWorker = ConnectFailStub
    try:
        page._start()
        drain(5)
        check("连接失败后无 Worker 引用", page._worker is None)
        check("连接失败后 cleanup 复位", page._cleanup_pending is False)
        check("连接失败后页面空闲", page.is_background_idle())
    finally:
        export_mod.ExportWorker = orig


# ============ 既有场景：关闭重入与取消幂等 ============
def test_close_reentrancy():
    print("\n[补充] 关闭重入与取消幂等")
    e_entered, e_release, e_ended = threading.Event(), threading.Event(), threading.Event()
    win = track(MainWindow())
    drain(10)

    orig_e = export_mod.ExportWorker

    def make_e(*a, **k):
        return ControlledExportWorker(*a, entered=e_entered, release=e_release,
                                      ended=e_ended, **k)

    closed = []
    orig_close = win.closeEvent

    def recorder(event):
        orig_close(event)
        if event.isAccepted():
            closed.append(True)

    try:
        export_mod.ExportWorker = make_e
        win.export._selected_names = {"张三"}
        win.export.fmt_checks["txt"].setChecked(True)
        import tempfile
        win.export.out_dir_edit.setText(tempfile.gettempdir())
        win.export._start()
        e_entered.wait(3)
        track_thread(win.export._worker)

        win.closeEvent = recorder
        for _ in range(3):
            win.close()
            drain(2)
        check("重入期间窗口保持打开", len(closed) == 0)
        meta = win.export._worker_meta
        check("重复关闭只发一次取消", meta is not None and meta["cancel_sent"] is True)

        e_release.set()
        drain(20)
        check("收尾后 all_background_done", win.all_background_done)
        check("最终关闭只批准一次", len(closed) == 1, "closed=%d" % len(closed))
    finally:
        e_release.set()
        export_mod.ExportWorker = orig_e
        win.closeEvent = orig_close


# ============ 既有场景：Loader 取消 ============
def test_loader_cancel():
    print("\n[补充] Loader 取消：CLOSING 与 join 清理上报")
    entered, release = threading.Event(), threading.Event()
    page = track(SearchPage(data_source_factory=BlockingLoaderFactory(entered, release)))
    check("Loader 已进入阻塞", entered.wait(3))

    idle = page.request_close()
    check("Loader 活动时关闭返回 False", idle is False)
    check("关闭后进入 CLOSING", page._state == search_mod.CLOSING)
    check("未新增 LOAD_CANCELLED 状态",
          not hasattr(search_mod, "LOAD_CANCELLED"))
    check("Loader 活动时页面非空闲", not page.is_background_idle())

    release.set()
    drain(20)
    check("Loader join 后引用清理", page._loader is None)
    check("Loader 结束后页面空闲", wait_idle(page))


# ============ T11 关闭流程中 CLOSING 状态保护 ============
def test_t11_closing_state_protection():
    print("\n[T11] 关闭流程中业务回调保持 CLOSING，直到线程安全清理")
    # Worker 侧：活动 Worker 收到 cancelled / failed / done 业务信号后状态仍为 CLOSING。
    w_entered, w_release, w_ended = threading.Event(), threading.Event(), threading.Event()
    page = track(SearchPage(data_source_factory=EmptyFactory()))
    drain(10)
    orig_s = search_mod.SearchWorker

    def make_s(*a, **k):
        return ControlledSearchWorker(w_entered, w_release, w_ended)

    try:
        search_mod.SearchWorker = make_s
        page.kw_edit.setText("明天")
        wide_dates(page)
        page._start()
        w_entered.wait(3)
        track_thread(page._worker)

        page.request_close()
        check("Worker 活动时进入 CLOSING", page._state == search_mod.CLOSING)

        page._on_cancelled()
        check("cancelled 后仍为 CLOSING", page._state == search_mod.CLOSING)
        page._on_failed("boom")
        check("failed 后仍为 CLOSING", page._state == search_mod.CLOSING)
        page._on_done({"matched": 1, "scanned": 2, "partial": False})
        check("done 后仍为 CLOSING", page._state == search_mod.CLOSING)
        check("Join 完成前页面非空闲", not page.is_background_idle())

        w_release.set()
        drain(15)
        check("Worker 退出后引用清理", page._worker is None)
        check("Worker 退出后页面空闲", wait_idle(page))
    finally:
        w_release.set()
        search_mod.SearchWorker = orig_s
        drain(10)

    # Loader 侧：关闭后 chats_ready / load_failed 回调不得覆盖 CLOSING。
    l_entered, l_release = threading.Event(), threading.Event()
    page2 = track(SearchPage(data_source_factory=BlockingLoaderFactory(l_entered, l_release)))
    l_entered.wait(3)
    page2.request_close()
    check("Loader 活动时进入 CLOSING", page2._state == search_mod.CLOSING)

    page2._on_chats_ready([], {"adapter": None, "loader": None, "total_anomalies": 0})
    check("chats_ready 后仍为 CLOSING", page2._state == search_mod.CLOSING)
    page2._on_load_failed("boom")
    check("load_failed 后仍为 CLOSING", page2._state == search_mod.CLOSING)
    check("Loader Join 完成前页面非空闲", not page2.is_background_idle())

    l_release.set()
    drain(15)
    check("Loader 退出后引用清理", page2._loader is None)
    check("Loader 退出后页面空闲", wait_idle(page2))


# ============ T10 线程残留核查 ============
def _dump_threads(tag):
    import gc
    running = []
    unfinished = []
    type_counts = {}
    for t in real_threads:
        tname = type(t).__name__
        type_counts[tname] = type_counts.get(tname, 0) + 1
        try:
            if t.isRunning():
                running.append(t)
            elif not t.wait(2000):
                unfinished.append(t)
        except RuntimeError as exc:
            # C++ 对象已 deleteLater 销毁：生产路径仅在 wait 成功后才 deleteLater，
            # 包装器已销毁即代表线程早已退出，不计入未退出。
            if "already deleted" not in str(exc):
                unfinished.append(t)
                print("  [debug] %s wait 异常: %r" % (tag, exc))
        except Exception as exc:
            unfinished.append(t)
            print("  [debug] %s wait 异常: %r" % (tag, exc))
    print("  [debug] %s 真实登记线程: %d, 仍运行: %d, wait 未退出: %d, 类型: %s"
          % (tag, len(real_threads), len(running), len(unfinished), type_counts))
    check("%s 无仍在运行的真实线程" % tag, len(running) == 0)
    check("%s 登记线程均有界退出" % tag, len(unfinished) == 0)
    app.processEvents()


def main():
    test_prepare_exception()
    test_t1_start_confirm_window()
    test_t2_classify_priority()
    test_t3_timer_isolation_export()
    test_t3_timer_isolation_search()
    test_t4_search_worker_ctor_exception()
    test_t5_dual_joint_cancel()
    test_t6_main_window_coordination()
    test_t7_close_start_protection()
    test_t8_meta_none_join_safety()
    test_t9_warning_timer_real()
    test_business_done_before_thread_end()
    test_delayed_join()
    test_close_reentrancy()
    test_loader_cancel()
    test_t11_closing_state_protection()

    drain(10)
    _dump_threads("end")
    import gc
    for widget in _alive:
        try:
            widget.deleteLater()
        except RuntimeError:
            pass
    drain(10)
    gc.collect()
    drain(10)
    print("\n结果: %d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
