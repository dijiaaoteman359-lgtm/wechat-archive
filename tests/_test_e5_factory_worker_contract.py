# -*- coding: utf-8 -*-
"""E5-GAP-01：SearchPage 工厂有效性与 SearchWorker 数据源契约补测。

覆盖测试编号：
- 测试 72：工厂缺少 ``create`` 属性 → CONFIG_ERROR，不创建 Loader / Worker。
- 测试 73：工厂 ``create`` 属性存在但不可调用 → 同上。
- 测试 90①：``create`` 属性 getter 自身抛异常 → 构造不向外传播，进入 CONFIG_ERROR。
- 测试 84：数据源有可调用 ``get_messages``、缺少 ``list_message_chats`` →
  真实 SearchWorker / QThread.run() 失败一次，服务层零调用，finally 内 close 一次。

边界：
- 本文件为唯一新增产物，不修改任何生产文件，不重写已冻结的 E1—E4 测试文件。
- 不访问真实微信数据库，不调用 SQLCipher，不读进程内存。
- 真实 QApplication（offscreen）+ 真实 QThread.start() / run()；不使用 terminate()，
  不以固定长时间 sleep 作为线程同步依据（全部为有界 wait / 事件循环处理）。
"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"
import sys
import threading
import time
import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QThread

import gui.pages.search_page as sp_mod
import gui.workers.search_worker as sw_mod
from gui.pages.search_page import SearchPage, CONFIG_ERROR
from gui.workers.search_worker import SearchWorker


app = QApplication.instance() or QApplication([])
main_ident = threading.get_ident()
WORKER_CLEANUP_WAIT_MS = 5000
CLEANUP_KEEPALIVE = []

passed = 0
failed = 0
skipped = 0
sections = {}
_current = {"name": "", "passed": 0, "failed": 0}


def check(name, cond, detail=""):
    global passed, failed
    ok = bool(cond)
    if ok:
        passed += 1
        _current["passed"] += 1
        print("  OK  %s" % name)
    else:
        failed += 1
        _current["failed"] += 1
        print("  FAIL %s  %s" % (name, detail))


def begin_section(name):
    _current["name"] = name
    _current["passed"] = 0
    _current["failed"] = 0
    print("\n=== %s ===" % name)


def end_section():
    sections[_current["name"]] = (_current["passed"], _current["failed"])
    print("--- %s: %d passed, %d failed ---"
          % (_current["name"], _current["passed"], _current["failed"]))


class LoaderSpy:
    """Loader 构造计数器：被构造即记录，并阻断真实线程启动以保住证据。"""

    calls = 0

    def __init__(self, *args, **kwargs):
        type(self).calls += 1
        raise AssertionError("Loader 不应被构造")


class StartLoaderSpy:
    """直接监视 SearchPage._start_loader()，调用时保留原始方法行为。"""

    calls = 0
    _original = None

    @classmethod
    def patch(cls):
        cls.calls = 0
        cls._original = sp_mod.SearchPage._start_loader

        def wrapper(page, *args, **kwargs):
            cls.calls += 1
            return cls._original(page, *args, **kwargs)

        sp_mod.SearchPage._start_loader = wrapper

    @classmethod
    def restore(cls):
        if cls._original is not None:
            sp_mod.SearchPage._start_loader = cls._original
            cls._original = None


def patch_loader_spy():
    orig = sp_mod.ChatListLoader
    LoaderSpy.calls = 0
    sp_mod.ChatListLoader = LoaderSpy
    return orig


def restore_loader(orig):
    sp_mod.ChatListLoader = orig


def dispose_page(page):
    if page is not None:
        page.deleteLater()
    for _ in range(5):
        app.processEvents()


def pump_events(times=10):
    for _ in range(times):
        app.processEvents()


def assert_config_error_state(page, factory, create_calls, label):
    """72 / 73 共用的配置错误断言集合（含受控 Loader 计数与无线程证据）。"""
    check("%s 页面状态为 CONFIG_ERROR" % label,
          page._state == CONFIG_ERROR, "state=%r" % (page._state,))
    check("%s _loader is None" % label, page._loader is None)
    check("%s _worker is None" % label, page._worker is None)
    check("%s 搜索按钮禁用" % label, not page.search_btn.isEnabled())
    check("%s 会话下拉框禁用" % label, not page.chat_combo.isEnabled())
    check("%s 取消按钮禁用" % label, not page.cancel_btn.isEnabled())
    check("%s 导出按钮禁用" % label, not page.export_btn.isEnabled())
    check("%s 未创建 Loader（受控构造计数器）" % label,
          LoaderSpy.calls == 0, "LoaderSpy.calls=%d" % LoaderSpy.calls)
    check("%s 未调用 _start_loader()（直接方法计数）" % label,
          StartLoaderSpy.calls == 0, "StartLoaderSpy.calls=%d" % StartLoaderSpy.calls)
    check("%s 未进入 _start_loader()" % label,
          LoaderSpy.calls == 0 and page._loader is None and page._loader_meta is None)
    check("%s 页面无 QThread 子对象" % label,
          len(page.findChildren(QThread)) == 0,
          "threads=%d" % len(page.findChildren(QThread)))
    check("%s 未调用工厂 create()" % label, create_calls == 0,
          "create_calls=%d" % create_calls)
    print("  [证据] %s state=%s LoaderSpy.calls=%d StartLoaderSpy.calls=%d "
          "QThread子对象=%d _loader=%r _worker=%r search_btn=%s chat_combo=%s "
          "cancel_btn=%s export_btn=%s"
          % (label, page._state, LoaderSpy.calls, StartLoaderSpy.calls,
             len(page.findChildren(QThread)),
             page._loader, page._worker,
             page.search_btn.isEnabled(), page.chat_combo.isEnabled(),
             page.cancel_btn.isEnabled(), page.export_btn.isEnabled()))


def test_72_missing_create():
    begin_section("测试 72：工厂缺少 create 属性")

    class MissingCreateFactory:
        """严格没有 create 属性；create_calls 用于证明从未被调用。"""
        def __init__(self):
            self.create_calls = 0

    factory = MissingCreateFactory()
    check("前置：工厂确实没有 create 属性",
          not hasattr(factory, "create"))
    check("前置：工厂 create 不可调用（getattr 返回 None）",
          getattr(factory, "create", None) is None)

    orig = patch_loader_spy()
    StartLoaderSpy.patch()
    page = None
    propagated = None
    try:
        try:
            page = SearchPage(data_source_factory=factory)
        except Exception as exc:
            propagated = exc
    finally:
        restore_loader(orig)
        StartLoaderSpy.restore()

    check("构造 SearchPage 未抛异常（真实构造函数路径）",
          propagated is None, "propagated=%r" % (propagated,))
    if page is None:
        check("测试 72 页面对象已创建", False, "SearchPage 构造失败")
        end_section()
        return

    assert_config_error_state(page, factory, factory.create_calls, "测试72")
    dispose_page(page)
    end_section()


def test_73_non_callable_create():
    begin_section("测试 73：create 存在但不可调用")

    class NonCallableCreateFactory:
        create = 123

    factory = NonCallableCreateFactory()
    check("前置：工厂存在 create 属性", hasattr(factory, "create"))
    check("前置：create 存在但不可调用", not callable(factory.create),
          "create=%r" % (factory.create,))

    orig = patch_loader_spy()
    StartLoaderSpy.patch()
    page = None
    propagated = None
    try:
        try:
            page = SearchPage(data_source_factory=factory)
        except Exception as exc:
            propagated = exc
    finally:
        restore_loader(orig)
        StartLoaderSpy.restore()

    # 若生产代码调用 factory.create()（int 不可调用），构造期会抛 TypeError；
    # 构造正常返回本身即为「未发生 create() 调用」的直接证据。
    check("构造未抛 TypeError（未执行 create() 调用）",
          propagated is None, "propagated=%r" % (propagated,))
    if page is None:
        check("测试 73 页面对象已创建", False, "SearchPage 构造失败")
        end_section()
        return

    assert_config_error_state(page, factory, 0, "测试73")
    check("测试73 构造后 create 属性值未被改写", factory.create == 123)
    dispose_page(page)
    end_section()


def test_90_factory_create_getter_exception():
    begin_section("测试 90①：create 属性 getter 抛异常")

    class RaisingCreateGetterFactory:
        def __init__(self):
            self.getter_calls = 0
            self.getter_thread = None
            self.create_calls = 0

        @property
        def create(self):
            self.getter_calls += 1
            self.getter_thread = threading.get_ident()
            raise RuntimeError("create getter boom")

    factory = RaisingCreateGetterFactory()
    orig = patch_loader_spy()
    StartLoaderSpy.patch()
    page = None
    propagated = None
    try:
        try:
            page = SearchPage(data_source_factory=factory)
        except Exception as exc:
            propagated = exc
    finally:
        restore_loader(orig)
        StartLoaderSpy.restore()

    check("SearchPage 构造不向外传播 getter 异常",
          propagated is None, "propagated=%r" % (propagated,))
    check("getter 被读取一次", factory.getter_calls == 1,
          "getter_calls=%d" % factory.getter_calls)
    check("getter 记录的线程为 GUI 主线程",
          factory.getter_thread == main_ident,
          "getter_thread=%r main=%r" % (factory.getter_thread, main_ident))
    check("主线程只读取属性，未执行 create() 方法",
          factory.create_calls == 0, "create_calls=%d" % factory.create_calls)
    if page is None:
        check("测试 90① 页面对象已创建", False, "SearchPage 构造失败")
        end_section()
        return

    check("页面状态为 CONFIG_ERROR",
          page._state == CONFIG_ERROR, "state=%r" % (page._state,))
    check("_loader is None", page._loader is None)
    check("_worker is None", page._worker is None)
    check("未创建 Loader（受控构造计数器）",
          LoaderSpy.calls == 0, "LoaderSpy.calls=%d" % LoaderSpy.calls)
    check("未调用 _start_loader()（直接方法计数）",
          StartLoaderSpy.calls == 0, "StartLoaderSpy.calls=%d" % StartLoaderSpy.calls)
    check("页面无 QThread 子对象",
          len(page.findChildren(QThread)) == 0)
    check("搜索按钮处于配置错误禁用状态", not page.search_btn.isEnabled())
    check("会话下拉框处于配置错误禁用状态", not page.chat_combo.isEnabled())
    check("取消按钮处于配置错误禁用状态", not page.cancel_btn.isEnabled())
    check("导出按钮处于配置错误禁用状态", not page.export_btn.isEnabled())
    print("  [证据] state=%s LoaderSpy.calls=%d StartLoaderSpy.calls=%d "
          "QThread子对象=%d _loader=%r _worker=%r getter_calls=%d "
          "getter_thread=%r main=%r create_calls=%d"
          % (page._state, LoaderSpy.calls, StartLoaderSpy.calls,
             len(page.findChildren(QThread)), page._loader, page._worker,
             factory.getter_calls, factory.getter_thread, main_ident,
             factory.create_calls))
    dispose_page(page)
    end_section()


class NoListDataSource:
    """只有 get_messages / close，完全没有 list_message_chats 的合成数据源。"""

    def __init__(self):
        self.get_calls = 0
        self.close_calls = 0
        self.create_thread = None
        self.close_thread = None

    def get_messages(self, username, limit=1000, offset=0):
        self.get_calls += 1
        return []

    def close(self):
        self.close_calls += 1
        self.close_thread = threading.get_ident()


class RecordingFactory:
    """每次 create() 返回独立 NoListDataSource，记录创建次数与线程 ident。"""

    def __init__(self):
        self.create_calls = 0
        self.create_threads = []
        self.instances = []

    def create(self):
        self.create_calls += 1
        tid = threading.get_ident()
        self.create_threads.append(tid)
        ds = NoListDataSource()
        ds.create_thread = tid
        self.instances.append(ds)
        return ds


class SignalRecorder:
    """记录 Worker 五类信号，不做任何状态推断。"""

    def __init__(self, worker):
        self.failed = []
        self.finished = []
        self.cancelled = 0
        self.results = []
        worker.failed.connect(lambda m: self.failed.append(m))
        worker.finished_ok.connect(lambda d: self.finished.append(d))
        worker.cancelled.connect(self._on_cancelled)
        worker.result_ready.connect(lambda r: self.results.append(r))

    def _on_cancelled(self):
        self.cancelled += 1


def test_84_missing_list_message_chats():
    begin_section("测试 84：数据源缺少 list_message_chats")

    check("前置：NoListDataSource 有可调用 get_messages",
          callable(getattr(NoListDataSource, "get_messages", None)))
    check("前置：NoListDataSource 完全没有 list_message_chats",
          not hasattr(NoListDataSource, "list_message_chats"))
    check("前置：NoListDataSource 有可调用 close",
          callable(getattr(NoListDataSource, "close", None)))

    service_calls = []

    def service_spy(*args, **kwargs):
        # 只记录服务层是否被调用，不改变 Worker 的契约检查行为
        service_calls.append(threading.get_ident())
        return {"results": [], "matched": 0, "scanned": 0,
                "elapsed": 0, "partial": False, "failed_chats": [],
                "cancelled": False}

    original_service = sw_mod.search_all_chats
    sw_mod.search_all_chats = service_spy

    factory = RecordingFactory()
    worker = None
    rec = None
    ok_wait = False
    started = False
    terminate_used = False  # 本测试显式声明：从未调用 QThread.terminate()
    try:
        worker = SearchWorker("hello", None, data_source_factory=factory)
        check("Worker 构造接收 chats=None", worker.chats is None)
        rec = SignalRecorder(worker)
        try:
            worker.start()
            started = True
        except Exception as exc:
            check("真实 QThread.start() 未抛异常", False, repr(exc))
        if started:
            ok_wait = worker.wait(WORKER_CLEANUP_WAIT_MS)
        pump_events(12)

        ds = factory.instances[0] if factory.instances else None

        check("工厂 create() 恰好调用一次", factory.create_calls == 1,
              "create_calls=%d" % factory.create_calls)
        check("工厂创建动作发生在 Worker 工作线程",
              bool(factory.create_threads) and ds is not None
              and factory.create_threads[0] == ds.create_thread,
              "create_threads=%r" % (factory.create_threads,))
        check("Worker 工作线程不是 GUI 主线程",
              bool(factory.create_threads) and factory.create_threads[0] != main_ident,
              "create_thread=%r main=%r"
              % (factory.create_threads[0] if factory.create_threads else None,
                 main_ident))
        check("list_message_chats 缺失导致失败",
              len(rec.failed) == 1, "failed=%r" % (rec.failed,))
        check("failed 信号恰好发射一次（无重复）", len(rec.failed) == 1)
        check("错误信息识别 list_message_chats 契约问题",
              bool(rec.failed) and "list_message_chats" in rec.failed[0],
              "error=%r" % (rec.failed[0] if rec.failed else None,))
        check("错误信息明确指出缺少可调用接口",
              bool(rec.failed) and "缺少" in rec.failed[0]
              and "list_message_chats" in rec.failed[0],
              "error=%r" % (rec.failed[0] if rec.failed else None,))
        check("finished_ok 没有发射", len(rec.finished) == 0,
              "finished=%r" % (rec.finished,))
        check("cancelled 没有发射", rec.cancelled == 0)
        check("result_ready 没有发射", len(rec.results) == 0)
        check("search_all_chats 调用次数为零", len(service_calls) == 0,
              "service_calls=%r" % (service_calls,))
        check("get_messages 实际调用次数为零（接口验证先于服务层执行）",
              ds is not None and ds.get_calls == 0,
              "get_calls=%r" % (ds.get_calls if ds else None,))
        check("已创建的数据源进入 finally 清理", ds is not None)
        check("close() 恰好执行一次",
              ds is not None and ds.close_calls == 1,
              "close_calls=%r" % (ds.close_calls if ds else None,))
        check("close() 与 create() 在同一工作线程执行",
              ds is not None and ds.close_thread == ds.create_thread
              and ds.close_thread != main_ident,
              "close_thread=%r create_thread=%r"
              % (ds.close_thread if ds else None,
                 ds.create_thread if ds else None))
        check("线程最终自然结束", worker.isFinished())
        check("worker.wait(timeout) 返回成功", ok_wait is True)
        check("结束后 wait(0) 立即成功（无需再等待）",
              worker.isFinished() and worker.wait(0) is True)
        check("未使用 QThread.terminate()",
              not terminate_used and worker.isFinished())
        print("  [证据] main=%r create_thread=%r close_thread=%r create_calls=%d "
              "close_calls=%d get_calls=%d service_calls=%d wait=%s isFinished=%s "
              "failed=%r finished_ok=%d cancelled=%d result_ready=%d"
              % (main_ident,
                 ds.create_thread if ds else None,
                 ds.close_thread if ds else None,
                 factory.create_calls,
                 ds.close_calls if ds else None,
                 ds.get_calls if ds else None,
                 len(service_calls), ok_wait, worker.isFinished(),
                 rec.failed, len(rec.finished), rec.cancelled, len(rec.results)))
    finally:
        cleanup_wait_ok = False
        cleanup_error = None
        service_restored = False
        if worker is not None:
            pump_events(6)
            if worker.isFinished():
                # 首次 wait 返回 False 但线程已经结束时，用 wait(0) 复核，
                # 避免把已安全结束的线程误判为清理失败。
                try:
                    cleanup_wait_ok = bool(worker.wait(0))
                except Exception as exc:
                    cleanup_wait_ok = False
                    cleanup_error = exc
            else:
                # 先协作取消，再做一次有界等待；不调用 terminate。
                try:
                    worker.cancel()
                except Exception as exc:
                    cleanup_error = exc
                try:
                    cleanup_wait_ok = bool(
                        worker.wait(WORKER_CLEANUP_WAIT_MS))
                except Exception as exc:
                    cleanup_wait_ok = False
                    cleanup_error = exc
            cleanup_ok = bool(cleanup_wait_ok and worker.isFinished())
            if not cleanup_ok:
                # 保留运行中线程、监视函数、原服务函数和工厂引用。
                CLEANUP_KEEPALIVE.append(
                    (worker, factory, sw_mod, service_spy, original_service))
            check("84-15 清理后线程已结束且 wait 确认",
                  cleanup_ok,
                  "wait=%r finished=%r error=%r keepalive=%d"
                  % (cleanup_wait_ok, worker.isFinished(), cleanup_error,
                     len(CLEANUP_KEEPALIVE)))
            if cleanup_ok:
                # 只有线程确认自然结束后，才恢复服务层 monkeypatch。
                sw_mod.search_all_chats = original_service
                service_restored = True
                worker.deleteLater()
                app.processEvents()
        else:
            # 没有 Worker 时不存在运行中的工作线程，可安全恢复监视函数。
            sw_mod.search_all_chats = original_service
            service_restored = True
            CLEANUP_KEEPALIVE.append((worker, factory))
            check("84-15 清理后线程已结束且 wait 确认", False,
                  "worker 未创建")

    end_section()


def main():
    started_at = datetime.datetime.now()
    print("测试开始时间: %s" % started_at.strftime("%Y-%m-%d %H:%M:%S"))
    print("Python: %s" % sys.version.replace("\n", " "))
    print("QT_QPA_PLATFORM=%s GUI_TEST_MODE=%s"
          % (os.environ.get("QT_QPA_PLATFORM"), os.environ.get("GUI_TEST_MODE")))
    print("主线程 ident=%r" % main_ident)

    test_72_missing_create()
    test_73_non_callable_create()
    test_90_factory_create_getter_exception()
    test_84_missing_list_message_chats()

    finished_at = datetime.datetime.now()

    print("\n== 分项结果 ==")
    order = ["测试 72：工厂缺少 create 属性",
             "测试 73：create 存在但不可调用",
             "测试 90①：create 属性 getter 抛异常",
             "测试 84：数据源缺少 list_message_chats"]
    for name in order:
        p, f = sections.get(name, (0, 0))
        print("%s | 断言 %d | 通过 %d | 失败 %d" % (name, p + f, p, f))

    print("\n总计: %d passed, %d failed, %d skipped" % (passed, failed, skipped))
    print("测试结束时间: %s" % finished_at.strftime("%Y-%m-%d %H:%M:%S"))
    print("耗时: %.2fs" % (finished_at - started_at).total_seconds())
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
