# -*- coding: utf-8 -*-
"""E5-GAP-02：清理异常三级兜底直接补测。

覆盖：
- S1 SearchWorker：close 失败 + log.emit 失败 → _record_cleanup_error 成功；
- S2 SearchWorker：close 失败 + log.emit 失败 + 记录器失败 → 最末级吞掉；
- L1 ChatListLoader：close 失败 + log.emit 失败 → _record_cleanup_error 成功；
- L2 ChatListLoader：close 失败 + log.emit 失败 + 记录器失败 → 最末级吞掉。

使用真实 QApplication、真实 Worker.start()、有界 QThread.wait(5000)，
通过 app.processEvents() 处理队列信号。不修改生产代码，不导入旧测试替身。
"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"

import datetime
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

from gui.workers.search_worker import SearchWorker
from gui.workers.chat_list_loader import ChatListLoader

app = QApplication.instance() or QApplication([])
MAIN_IDENT = threading.get_ident()
WAIT_MS = 5000
KEEPALIVE = []

PASSED = 0
FAILED = 0
SKIPPED = 0
CASES = []


def check(name, cond, detail=""):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print("  OK  %s" % name)
    else:
        FAILED += 1
        suffix = (" | " + str(detail)) if detail else ""
        print("  FAIL %s%s" % (name, suffix))


def pump_events(times=20):
    for _ in range(times):
        app.processEvents()


def run_case(label, fn):
    global PASSED, FAILED
    before_passed = PASSED
    before_failed = FAILED
    print("\n=== %s ===" % label)
    try:
        fn()
    except Exception as exc:
        FAILED += 1
        print("  FAIL 场景执行异常 | %s: %s" % (type(exc).__name__, exc))
    case_passed = PASSED - before_passed
    case_failed = FAILED - before_failed
    CASES.append((label, case_passed, case_failed))
    print("--- %s: %d passed, %d failed ---" % (label, case_passed, case_failed))


class FakeDataSource:
    """最小数据源；close 每次抛出同一个预创建异常对象。"""

    def __init__(self, close_error):
        self.close_error = close_error
        self.list_calls = 0
        self.get_calls = 0
        self.close_calls = 0
        self.list_thread = None
        self.get_thread = None
        self.close_thread = None

    def list_message_chats(self):
        self.list_calls += 1
        self.list_thread = threading.get_ident()
        return [{"username": "u1", "name": "会话一", "message_count": 1}]

    def get_messages(self, username, limit=1000, offset=0):
        self.get_calls += 1
        self.get_thread = threading.get_ident()
        if offset != 0:
            return []
        return [{
            "local_id": 1,
            "shard": "shard.db",
            "type": "text",
            "content": "needle",
            "sender_username": "发送者",
            "create_time": 1700000000,
        }]

    def close(self):
        self.close_calls += 1
        self.close_thread = threading.get_ident()
        raise self.close_error


class FakeFactory:
    """记录 create 次数、create 线程及返回实例。"""

    def __init__(self, close_error):
        self.close_error = close_error
        self.create_calls = 0
        self.create_thread = None
        self.instances = []

    def create(self):
        self.create_calls += 1
        self.create_thread = threading.get_ident()
        ds = FakeDataSource(self.close_error)
        self.instances.append(ds)
        return ds


class BrokenLog:
    """实例级 log 替身：记录调用并抛出确定异常。"""

    def __init__(self):
        self.emit_calls = 0
        self.args = []
        self.error = RuntimeError("injected log failure")

    def emit(self, *args):
        self.emit_calls += 1
        self.args.append(args)
        raise self.error


class FailingRecorder:
    """实例级 _record_cleanup_error 替身：只接收一个 exc 参数并抛异常。"""

    def __init__(self):
        self.calls = 0
        self.received = None
        self.error = RuntimeError("injected record failure")

    def __call__(self, exc):
        self.calls += 1
        self.received = exc
        raise self.error


class CountingList(list):
    """仅替换 Worker 内部异常列表，不替换生产 _record_cleanup_error 方法。"""

    def __init__(self):
        super().__init__()
        self.append_calls = 0

    def append(self, item):
        self.append_calls += 1
        super().append(item)


class SearchSignals:
    def __init__(self, worker):
        self.finished_ok = []
        self.failed = []
        self.cancelled = 0
        self.result_ready = []
        self.qthread_finished = 0
        worker.finished_ok.connect(self._on_finished_ok)
        worker.failed.connect(self._on_failed)
        worker.cancelled.connect(self._on_cancelled)
        worker.result_ready.connect(self._on_result_ready)
        worker.finished.connect(self._on_thread_finished)

    def _on_finished_ok(self, stats):
        self.finished_ok.append(stats)

    def _on_failed(self, message):
        self.failed.append(message)

    def _on_cancelled(self):
        self.cancelled += 1

    def _on_result_ready(self, results):
        self.result_ready.append(results)

    def _on_thread_finished(self):
        self.qthread_finished += 1


class LoaderSignals:
    def __init__(self, loader):
        self.chats_ready = []
        self.load_failed = []
        self.qthread_finished = 0
        loader.chats_ready.connect(self._on_chats_ready)
        loader.load_failed.connect(self._on_load_failed)
        loader.finished.connect(self._on_thread_finished)

    def _on_chats_ready(self, chats, diagnostics):
        self.chats_ready.append((chats, diagnostics))

    def _on_load_failed(self, message):
        self.load_failed.append(message)

    def _on_thread_finished(self):
        self.qthread_finished += 1


def cleanup_thread(thread, factory, label):
    """确认线程自然结束后才 deleteLater；仍在运行时保留引用。"""
    if thread is None:
        return False
    if not thread.isFinished():
        if hasattr(thread, "cancel"):
            thread.cancel()
        thread.wait(WAIT_MS)
        pump_events(8)
    finished = bool(thread.isFinished())
    if finished:
        thread.deleteLater()
        app.processEvents()
    else:
        KEEPALIVE.append((thread, factory))
    check("%s 清理时线程已结束" % label, finished,
          "isFinished=%r keepalive=%d" % (finished, len(KEEPALIVE)))
    return finished


def _search_worker_case(label, replace_recorder):
    close_error = RuntimeError("%s original close failure" % label)
    factory = FakeFactory(close_error)
    worker = SearchWorker("needle", None, data_source_factory=factory)
    broken_log = BrokenLog()
    worker.log = broken_log
    recorder = FailingRecorder() if replace_recorder else None
    cleanup_list = None
    if recorder is not None:
        worker._record_cleanup_error = recorder
    else:
        cleanup_list = CountingList()
        worker._cleanup_errors = cleanup_list
    rec = SearchSignals(worker)
    started = False
    wait_ok = False
    try:
        worker.start()
        started = True
        wait_ok = bool(worker.wait(WAIT_MS))
        pump_events()
        check("%s Worker 真实 start() 启动" % label, started)
        check("%s wait(5000) 成功" % label, wait_ok)
        check("%s isFinished() 为真" % label, worker.isFinished())
        check("%s QThread.finished 恰好一次" % label,
              rec.qthread_finished == 1,
              "qthread_finished=%d" % rec.qthread_finished)
        check("%s Factory.create 恰好一次" % label,
              factory.create_calls == 1,
              "create_calls=%d" % factory.create_calls)
        ds = factory.instances[0] if factory.instances else None
        check("%s close() 恰好一次" % label,
              ds is not None and ds.close_calls == 1,
              "close_calls=%r" % (ds.close_calls if ds else None))
        check("%s create/close 线程 ID 一致" % label,
              ds is not None and factory.create_thread == ds.close_thread,
              "create=%r close=%r"
              % (factory.create_thread, ds.close_thread if ds else None))
        check("%s close() 在 Worker 工作线程内" % label,
              ds is not None and ds.close_thread == factory.create_thread
              and ds.close_thread != MAIN_IDENT,
              "main=%r close=%r"
              % (MAIN_IDENT, ds.close_thread if ds else None))
        check("%s BrokenLog.emit 恰好一次" % label,
              broken_log.emit_calls == 1,
              "emit_calls=%d" % broken_log.emit_calls)
        errors = worker.cleanup_errors()
        if replace_recorder:
            check("%s 注入记录器恰好一次" % label,
                  recorder.calls == 1,
                  "calls=%d" % recorder.calls)
            check("%s 记录器收到原始 close 异常" % label,
                  recorder.received is close_error,
                  "received=%r" % (recorder.received,))
            check("%s cleanup_errors 为空" % label,
                  errors == [],
                  "cleanup_errors=%r" % (errors,))
        else:
            check("%s cleanup_errors 恰好一项" % label,
                  len(errors) == 1,
                  "cleanup_errors=%r" % (errors,))
            check("%s 记录项是原始 close 异常" % label,
                  bool(errors) and errors[0] is close_error,
                  "errors=%r" % (errors,))
            check("%s 生产记录器 append 恰好一次" % label,
                  cleanup_list.append_calls == 1,
                  "append_calls=%r"
                  % (cleanup_list.append_calls if cleanup_list else None))
        check("%s finished_ok 恰好一次" % label,
              len(rec.finished_ok) == 1,
              "finished_ok=%d" % len(rec.finished_ok))
        check("%s failed 未发出" % label,
              len(rec.failed) == 0,
              "failed=%r" % (rec.failed,))
        check("%s cancelled 未发出" % label,
              rec.cancelled == 0,
              "cancelled=%d" % rec.cancelled)
        check("%s result_ready 恰好一次" % label,
              len(rec.result_ready) == 1,
              "result_ready=%d" % len(rec.result_ready))
        print("[证据] %s main=%r create_thread=%r close_thread=%r "
              "create_calls=%d close_calls=%d log_emit=%d qthread_finished=%d "
              "finished_ok=%d failed=%d cancelled=%d cleanup_errors=%d "
              "record_calls=%r"
              % (label, MAIN_IDENT, factory.create_thread,
                 ds.close_thread if ds else None, factory.create_calls,
                 ds.close_calls if ds else -1, broken_log.emit_calls,
                 rec.qthread_finished, len(rec.finished_ok),
                 len(rec.failed), rec.cancelled, len(errors),
                 recorder.calls if recorder is not None
                 else (cleanup_list.append_calls if cleanup_list else None)))
    finally:
        cleanup_thread(worker, factory, label)


def _loader_case(label, replace_recorder):
    close_error = RuntimeError("%s original close failure" % label)
    factory = FakeFactory(close_error)
    loader = ChatListLoader(factory)
    broken_log = BrokenLog()
    loader.log = broken_log
    recorder = FailingRecorder() if replace_recorder else None
    cleanup_list = None
    if recorder is not None:
        loader._record_cleanup_error = recorder
    else:
        cleanup_list = CountingList()
        loader._cleanup_errors = cleanup_list
    rec = LoaderSignals(loader)
    started = False
    wait_ok = False
    try:
        loader.start()
        started = True
        wait_ok = bool(loader.wait(WAIT_MS))
        pump_events()
        check("%s Loader 真实 start() 启动" % label, started)
        check("%s wait(5000) 成功" % label, wait_ok)
        check("%s isFinished() 为真" % label, loader.isFinished())
        check("%s QThread.finished 恰好一次" % label,
              rec.qthread_finished == 1,
              "qthread_finished=%d" % rec.qthread_finished)
        check("%s Factory.create 恰好一次" % label,
              factory.create_calls == 1,
              "create_calls=%d" % factory.create_calls)
        ds = factory.instances[0] if factory.instances else None
        check("%s close() 恰好一次" % label,
              ds is not None and ds.close_calls == 1,
              "close_calls=%r" % (ds.close_calls if ds else None))
        check("%s create/close 线程 ID 一致" % label,
              ds is not None and factory.create_thread == ds.close_thread,
              "create=%r close=%r"
              % (factory.create_thread, ds.close_thread if ds else None))
        check("%s close() 在 Loader 工作线程内" % label,
              ds is not None and ds.close_thread == factory.create_thread
              and ds.close_thread != MAIN_IDENT,
              "main=%r close=%r"
              % (MAIN_IDENT, ds.close_thread if ds else None))
        check("%s BrokenLog.emit 恰好一次" % label,
              broken_log.emit_calls == 1,
              "emit_calls=%d" % broken_log.emit_calls)
        errors = loader.cleanup_errors()
        if replace_recorder:
            check("%s 注入记录器恰好一次" % label,
                  recorder.calls == 1,
                  "calls=%d" % recorder.calls)
            check("%s 记录器收到原始 close 异常" % label,
                  recorder.received is close_error,
                  "received=%r" % (recorder.received,))
            check("%s cleanup_errors 为空" % label,
                  errors == [],
                  "cleanup_errors=%r" % (errors,))
        else:
            check("%s cleanup_errors 恰好一项" % label,
                  len(errors) == 1,
                  "cleanup_errors=%r" % (errors,))
            check("%s 记录项是原始 close 异常" % label,
                  bool(errors) and errors[0] is close_error,
                  "errors=%r" % (errors,))
            check("%s 生产记录器 append 恰好一次" % label,
                  cleanup_list.append_calls == 1,
                  "append_calls=%r"
                  % (cleanup_list.append_calls if cleanup_list else None))
        check("%s chats_ready 恰好一次" % label,
              len(rec.chats_ready) == 1,
              "chats_ready=%d" % len(rec.chats_ready))
        check("%s load_failed 未发出" % label,
              len(rec.load_failed) == 0,
              "load_failed=%r" % (rec.load_failed,))
        print("[证据] %s main=%r create_thread=%r close_thread=%r "
              "create_calls=%d close_calls=%d log_emit=%d qthread_finished=%d "
              "chats_ready=%d load_failed=%d cleanup_errors=%d "
              "record_calls=%r"
              % (label, MAIN_IDENT, factory.create_thread,
                 ds.close_thread if ds else None, factory.create_calls,
                 ds.close_calls if ds else -1, broken_log.emit_calls,
                 rec.qthread_finished, len(rec.chats_ready),
                 len(rec.load_failed), len(errors),
                 recorder.calls if recorder is not None
                 else (cleanup_list.append_calls if cleanup_list else None)))
    finally:
        cleanup_thread(loader, factory, label)


def test_s1_search_log_failure_record_success():
    _search_worker_case("S1", replace_recorder=False)


def test_s2_search_record_failure_swallowed():
    _search_worker_case("S2", replace_recorder=True)


def test_l1_loader_log_failure_record_success():
    _loader_case("L1", replace_recorder=False)


def test_l2_loader_record_failure_swallowed():
    _loader_case("L2", replace_recorder=True)


def main():
    started_at = datetime.datetime.now()
    print("测试开始时间: %s" % started_at.strftime("%Y-%m-%d %H:%M:%S"))
    print("Python: %s" % sys.version.replace("\n", " "))
    print("QT_QPA_PLATFORM=%s GUI_TEST_MODE=%s"
          % (os.environ.get("QT_QPA_PLATFORM"), os.environ.get("GUI_TEST_MODE")))
    print("主线程 ident=%r" % MAIN_IDENT)

    run_case("S1 SearchWorker close失败 + log失败 → 记录成功",
             test_s1_search_log_failure_record_success)
    run_case("S2 SearchWorker close失败 + log失败 + 记录器失败 → 最末级吞掉",
             test_s2_search_record_failure_swallowed)
    run_case("L1 ChatListLoader close失败 + log失败 → 记录成功",
             test_l1_loader_log_failure_record_success)
    run_case("L2 ChatListLoader close失败 + log失败 + 记录器失败 → 最末级吞掉",
             test_l2_loader_record_failure_swallowed)

    check("全局：无遗留运行中的 QThread", len(KEEPALIVE) == 0,
          "keepalive=%d" % len(KEEPALIVE))

    finished_at = datetime.datetime.now()
    print("\n== 分项结果 ==")
    for label, passed, failed in CASES:
        print("%s | 通过 %d | 失败 %d" % (label, passed, failed))
    total_passed = PASSED
    total_failed = FAILED
    total_skipped = SKIPPED
    print("\n总计: %d passed, %d failed, %d skipped"
          % (total_passed, total_failed, total_skipped))
    print("测试结束时间: %s" % finished_at.strftime("%Y-%m-%d %H:%M:%S"))
    print("耗时: %.2fs" % (finished_at - started_at).total_seconds())
    return 0 if (total_failed == 0 and total_skipped == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
