# -*- coding: utf-8 -*-
"""主窗口集成测试（E3：所有后台任务的运行/关闭时序由 Event 确定性证明，不依赖固定 sleep）。"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"
import sys, time, tempfile, threading
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QSettings, QThread, Signal
from gui.config import APP_ORG, APP_NAME, KEY_OUTPUT_DIR
from gui.main_window import MainWindow
from gui.workers.export_worker import ExportWorker
from gui.pages.search_page import (
    READY, READY_WITH_ANOMALIES, EMPTY_CHATS, LOAD_FAILED, CONFIG_ERROR,
)

LOADER_TERMINAL = {READY, READY_WITH_ANOMALIES, EMPTY_CHATS, LOAD_FAILED, CONFIG_ERROR}
ENTER_TIMEOUT = 3.0      # 主线程等待 Worker 进入 run()，单位秒
RELEASE_TIMEOUT = 15.0   # 桩在 run() 中等待 release，单位秒
THREAD_WAIT_MS = 17000   # 主线程 QThread.wait() 等待线程结束，单位毫秒


def wait_none(app, pages, timeout=10):
    """等待页面引用中的 Worker 全部清理为 None。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if all(p._worker is None for p in pages):
            return True
        time.sleep(0.05)
    return False


def wait_loader(page, timeout=10):
    """等待 Loader 进入终态；启动过 Loader 的页面还须确认 Loader 引用已清理。

    CONFIG_ERROR 且从未启动 Loader 的页面不要求 Loader 引用条件；超时返回 False。
    """
    t0 = time.time()
    while time.time() - t0 < timeout:
        app = QApplication.instance()
        if app is not None:
            app.processEvents()
        if page._state in LOADER_TERMINAL:
            if page._state == CONFIG_ERROR:
                return True
            if page._loader is None:
                return True
        time.sleep(0.05)
    return False


def drain(app, n=20):
    for _ in range(n):
        app.processEvents(); time.sleep(0.05)


def end_evidence(worker):
    """线程结束的明确证据：finished 信号独立 Event 已置位。

    不通过捕获 RuntimeError 反推结束；C++ 对象已被 deleteLater 时，只有 finished
    信号曾经送达并置位 Event，才能判定成功结束。
    """
    ev = getattr(worker, "ended", None)
    return ev is not None and ev.is_set()


def _wait_confirmed(worker):
    """真实 QThread.wait() 返回 True 的记录；与 finished 信号证据相互独立。"""
    ev = getattr(worker, "wait_confirmed", None)
    return ev is not None and ev.is_set()


def wait_thread(worker, timeout_ms=THREAD_WAIT_MS):
    """有界等待桩线程自然结束（QThread.wait，单位毫秒）；不使用 terminate()。

    仅当 wait() 返回 True 才置位 wait_confirmed；RuntimeError 记 False，
    结束判定仍需结合 end_evidence()。
    """
    try:
        ok = worker.wait(timeout_ms)
    except RuntimeError:
        return False
    if ok:
        worker.wait_confirmed.set()
    return ok


def release_and_join(workers, app, timeout_ms=THREAD_WAIT_MS):
    """统一释放并收尾一组【已成功启动】的测试桩。

    1. 只接收 start() 正常返回的 Worker；None 不入清理流程；
    2. 先对所有桩调用 release.set()，避免先 join 某个桩时其他桩继续阻塞；
    3. 逐一有界等待线程自然结束，保存每个 wait() 返回值；RuntimeError 记 False；
    4. 处理 finished 信号与页面引用清理；成功条件：所有 wait() 均返回 True，
       且所有 finished 独立 Event（end_evidence）均已置位；返回 (是否全部结束, 列表)。
    不使用 terminate()，不提前 deleteLater。
    """
    started = [w for w in workers if w is not None]
    for w in started:
        rel = getattr(w, "release", None)
        if rel is not None:
            rel.set()
    wait_results = []
    for w in started:
        if _wait_confirmed(w):
            # 复用此前真实取得的 wait() 成功结果，避免对已 deleteLater 的对象重复调用 C++ 方法。
            wait_results.append(True)
            continue
        try:
            ok = w.wait(timeout_ms)
        except RuntimeError:
            ok = False
        if ok:
            w.wait_confirmed.set()
        wait_results.append(ok)
    if app is not None:
        app.processEvents()
    ok = (
        all(wait_results)
        and all(_wait_confirmed(w) for w in started)
        and all(end_evidence(w) for w in started)
    )
    return ok, started


def attach_export_stub(page, worker):
    """把 Event 控制型导出桩接到 ExportPage，按 _start 既有接线契约设置引用与清理标记。"""
    worker.progress.connect(page._on_progress)
    worker.log.connect(page._on_log)
    worker.finished_ok.connect(page._on_done)
    worker.failed.connect(page._on_failed)
    worker.cancelled.connect(page._on_cancelled)
    worker.finished.connect(page._on_thread_finished)
    worker.finished.connect(worker.ended.set)
    page._worker = worker
    page._cleanup_pending = True


def attach_search_stub(page, worker):
    """把 Event 控制型搜索桩接到 SearchPage，按 _start 既有接线契约设置引用与清理标记。"""
    worker.progress.connect(page._on_progress)
    worker.log.connect(lambda m: None)
    worker.result_ready.connect(page._on_results)
    worker.finished_ok.connect(page._on_done)
    worker.failed.connect(page._on_failed)
    worker.cancelled.connect(page._on_cancelled)
    worker.finished.connect(page._on_thread_finished)
    worker.finished.connect(worker.ended.set)
    page._worker = worker
    page._cleanup_pending = True


def wait_entered(worker, label):
    """有界等待桩进入 run()；超时返回 False，不把未进入当作成功。"""
    return worker.entered.wait(ENTER_TIMEOUT)


class SlowWorker(ExportWorker):
    """Event 控制型导出桩：进入 run 后等待主线程 release，再发射原有 finished_ok。"""

    def __init__(self, chats, formats, out_dir, parent=None):
        super().__init__(chats, formats, out_dir, parent)
        self.entered = threading.Event()
        self.release = threading.Event()
        self.ended = threading.Event()
        self.wait_confirmed = threading.Event()

    def run(self):
        self.entered.set()
        if not self.release.wait(RELEASE_TIMEOUT):
            self.failed.emit("等待释放超时")
            return
        self.finished_ok.emit({"done": 1, "skipped": 0})


class SlowSearchWorker(QThread):
    """关闭协调用的 Event 控制型搜索桩（不读数据源、不复制搜索逻辑）。

    仅用于主窗口双 Worker / 错峰关闭时序校验；真实搜索行为由 Worker 与页面测试覆盖。
    """
    progress = Signal(int, int)
    log = Signal(str)
    result_ready = Signal(list)
    finished_ok = Signal(dict)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cancel = threading.Event()
        self.entered = threading.Event()
        self.release = threading.Event()
        self.ended = threading.Event()
        self.wait_confirmed = threading.Event()

    def cancel(self):
        self._cancel.set()

    def run(self):
        self.entered.set()
        if not self.release.wait(RELEASE_TIMEOUT):
            self.failed.emit("等待释放超时")
            return
        self.finished_ok.emit({"matched": 0, "scanned": 0})


def main():
    app = QApplication.instance() or QApplication([])
    passed = failed = 0
    def check(n, c):
        nonlocal passed, failed
        if c: print(f"  OK  {n}"); passed += 1
        else: print(f"  FAIL {n}"); failed += 1

    s = QSettings(APP_ORG, APP_NAME)
    had = s.contains(KEY_OUTPUT_DIR)
    old = s.value(KEY_OUTPUT_DIR, "")

    w = MainWindow()
    check("主窗口创建", w is not None)
    check("6页面存在", all(k in w.pages for k in ["home","export","search","files","settings","about"]))
    check("Loader 完成", wait_loader(w.search))

    old_ref = w.export
    w._switch("search"); w._switch("files"); w._switch("export")
    check("切换不重建", w.export is old_ref)

    tmp = tempfile.mkdtemp()
    w.settings.out_dir_edit.setText(tmp)
    w.settings._save()
    check("导出页同步", w.export.out_dir_edit.text() == tmp)
    check("文件页同步", w.files.path_edit.text() == tmp)

    out_dir = os.path.join(tempfile.gettempdir(), "gui_test_out2")
    os.makedirs(out_dir, exist_ok=True)
    w.export.out_dir_edit.setText(out_dir)
    w.export.chat_list.item(0).setCheckState(Qt.Checked)
    w.export.fmt_checks["txt"].setChecked(True)

    # 真实 ExportPage._start() 启动真实 ExportWorker：只验证创建、最终结束与引用清理，
    # 不依赖 start() 后即时 isRunning()。
    w.export._start()
    check("真实导出 Worker 已创建", w.export._worker is not None)
    check("真实导出任务完成清理", wait_none(app, [w.export]))

    # Event 控制型导出桩：验证执行期间切换页面不重建实例、Worker 引用关系保持。
    sw_ctrl = None
    started_ctrl = []
    try:
        sw_ctrl = SlowWorker([("x", 1)], ["txt"], out_dir)
        attach_export_stub(w.export, sw_ctrl)
        sw_ctrl.start()
        started_ctrl.append(sw_ctrl)
        exp_entered = wait_entered(sw_ctrl, "导出桩")
        check("导出桩已进入运行", exp_entered)
        w._switch("search"); w._switch("files"); w._switch("export")
        check("运行期间切换页面未重建实例", w.export is old_ref)
        check("运行期间 Worker 引用保持", w.export._worker is sw_ctrl)
    finally:
        ctrl_ok, _ = release_and_join(started_ctrl, app)
    check("导出桩结束清理", wait_none(app, [w.export]))
    check("导出桩线程有界结束", ctrl_ok)

    # 真实快速搜索（Loader 已在前面等待完成）
    w.search.kw_edit.setText("明天")
    w.search._start()
    check("搜索 Worker 已创建", w.search._worker is not None)
    check("搜索完成清理", wait_none(app, [w.search]))

    # 取消生命周期：用 Event 控制桩进入执行阶段后再取消；不桩报未发生的取消成功。
    sw_cancel = None
    started_cancel = []
    try:
        sw_cancel = SlowSearchWorker()
        attach_search_stub(w.search, sw_cancel)
        sw_cancel.start()
        started_cancel.append(sw_cancel)
        cancel_entered = wait_entered(sw_cancel, "搜索取消桩")
        check("取消桩已进入运行", cancel_entered)
        w.search._cancel()
    finally:
        cancel_ok, _ = release_and_join(started_cancel, app)
    check("取消后引用清理", wait_none(app, [w.search]))
    check("取消桩线程有界结束", cancel_ok)

    # 再次真实启动搜索：新 Worker 与上一桩实例不同。
    w.search._start()
    check("新搜索 Worker", w.search._worker is not None and w.search._worker is not sw_cancel)
    check("重启搜索清理", wait_none(app, [w.search]))

    # 双 Worker 关闭：两个 Event 控制桩，分别确认进入执行后再拦截关闭。
    exp_dual = None
    search_dual = None
    started_dual = []
    try:
        exp_dual = SlowWorker([("x", 1)], ["txt"], out_dir)
        attach_export_stub(w.export, exp_dual)
        exp_dual.start()
        started_dual.append(exp_dual)
        exp_dual_entered = wait_entered(exp_dual, "双运行导出桩")
        search_dual = SlowSearchWorker()
        attach_search_stub(w.search, search_dual)
        search_dual.start()
        started_dual.append(search_dual)
        search_dual_entered = wait_entered(search_dual, "双运行搜索桩")
        check("双桩均已进入运行", exp_dual_entered and search_dual_entered)
        check("双运行", exp_dual.isRunning() and search_dual.isRunning())

        closed = []
        orig = w.closeEvent
        def fake(e):
            orig(e)
            if e.isAccepted(): closed.append(True)
        w.closeEvent = fake
        w.close()
        app.processEvents()
        check("首次关闭拦截", not closed)
    finally:
        dual_ok, _ = release_and_join(started_dual, app)
    check("双 Worker 清理", wait_none(app, [w.export, w.search], timeout=10))
    check("双桩线程有界结束", dual_ok)

    # 单 Worker 关闭（Event 控制型导出桩）
    exp_single = None
    started_single = []
    closed = []
    try:
        exp_single = SlowWorker([("x", 1)], ["txt"], out_dir)
        attach_export_stub(w.export, exp_single)
        exp_single.start()
        started_single.append(exp_single)
        exp_single_entered = wait_entered(exp_single, "单运行导出桩")
        check("单运行导出桩已进入", exp_single_entered)
        w.close()
        app.processEvents()
        check("单关闭拦截", not closed)
    finally:
        single_ok, _ = release_and_join(started_single, app)
    check("单 Worker 清理", wait_none(app, [w.export], timeout=10))
    check("单桩线程有界结束", single_ok)
    drain(app)
    check("单 Worker 窗口最终关闭", len(closed) == 1)

    # 错峰关闭：搜索桩先结束，导出桩后结束；外层 finally 兜底释放两个桩。
    w2 = MainWindow()
    check("w2 Loader 完成", wait_loader(w2.search))
    w2.export.out_dir_edit.setText(out_dir)
    exp_stagger = None
    search_stagger = None
    started_stagger = []
    closed2 = []
    try:
        exp_stagger = SlowWorker([("x", 1)], ["txt"], out_dir)
        attach_export_stub(w2.export, exp_stagger)
        exp_stagger.start()
        started_stagger.append(exp_stagger)
        exp_stagger_entered = wait_entered(exp_stagger, "错峰导出桩")
        search_stagger = SlowSearchWorker()
        attach_search_stub(w2.search, search_stagger)
        search_stagger.start()
        started_stagger.append(search_stagger)
        search_stagger_entered = wait_entered(search_stagger, "错峰搜索桩")
        check("错峰双桩均已进入运行", exp_stagger_entered and search_stagger_entered)

        orig2 = w2.closeEvent
        def fake2(e):
            orig2(e)
            if e.isAccepted(): closed2.append(True)
        w2.closeEvent = fake2
        w2.close()
        app.processEvents()
        check("错峰首次拦截", not closed2)

        # 只释放搜索桩；wait 返回值与 ended Event 双重确认结束后，再等待页面引用清理。
        search_stagger.release.set()
        search_joined = wait_thread(search_stagger)
        app.processEvents()
        check("搜索桩有界结束", search_joined and end_evidence(search_stagger))
        check("搜索先清理", wait_none(app, [w2.search], timeout=5))
        check("导出仍运行", w2.export._worker is not None and w2.export._worker.isRunning())
        check("错峰窗口未关闭", not closed2)
        exp_stagger.release.set()
        export_joined = wait_thread(exp_stagger)
        app.processEvents()
        check("导出桩有界结束", export_joined and end_evidence(exp_stagger))
        check("导出最终清理", wait_none(app, [w2.export], timeout=10))
        drain(app)
        check("错峰最终关闭", len(closed2) == 1)
    finally:
        stagger_ok, _ = release_and_join(started_stagger, app)
    check("错峰双桩线程有界结束", stagger_ok)

    # 独立单 Worker 关闭（Event 控制型导出桩）
    w3 = MainWindow()
    check("w3 Loader 完成", wait_loader(w3.search))
    w3.export.out_dir_edit.setText(out_dir)
    w3.export.chat_list.item(0).setCheckState(Qt.Checked)
    w3.export.fmt_checks["txt"].setChecked(True)
    exp_alone = None
    started_alone = []
    closed3 = []
    try:
        exp_alone = SlowWorker([("x", 1)], ["txt"], out_dir)
        attach_export_stub(w3.export, exp_alone)
        exp_alone.start()
        started_alone.append(exp_alone)
        exp_alone_entered = wait_entered(exp_alone, "独立单导出桩")
        check("独立单桩已进入运行", exp_alone_entered)
        orig3 = w3.closeEvent
        def fake3(e):
            orig3(e)
            if e.isAccepted(): closed3.append(True)
        w3.closeEvent = fake3
        w3.close()
        app.processEvents()
        check("独立单拦截", not closed3)
    finally:
        alone_ok, _ = release_and_join(started_alone, app)
    check("独立单清理", wait_none(app, [w3.export], timeout=10))
    check("独立单桩线程有界结束", alone_ok)
    drain(app)
    check("独立单最终关闭", len(closed3) == 1)

    w3.export.request_close(); w3.search.request_close()
    wait_none(app, [w3.export, w3.search], timeout=5)
    for p in [w3.export, w3.search, w3.files, w3.settings, w3.home, w3.about]:
        p.deleteLater()
    drain(app)

    # 清理 w2
    w2.export.request_close(); w2.search.request_close()
    wait_none(app, [w2.export, w2.search], timeout=5)
    for p in [w2.export, w2.search, w2.files, w2.settings, w2.home, w2.about]:
        p.deleteLater()
    drain(app)

    # 清理 w
    for p in [w.export, w.search]:
        p.request_close()
    ok = wait_none(app, [w.export, w.search], timeout=5)
    check("最终 Worker 清理", ok)
    for p in [w.export, w.search, w.files, w.settings, w.home, w.about]:
        p.deleteLater()
    drain(app)

    s = QSettings(APP_ORG, APP_NAME)
    if had: s.setValue(KEY_OUTPUT_DIR, old)
    else: s.remove(KEY_OUTPUT_DIR)
    s.sync()

    print(f"\n结果: {passed} passed, {failed} failed")
    return failed


if __name__ == "__main__":
    sys.exit(main())
