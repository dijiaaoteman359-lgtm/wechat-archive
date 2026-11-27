# -*- coding: utf-8 -*-
"""E5 FakeDB 集成补测（测试 69、71）。

依据：
- reports/E5/E5_FakeDB_最小补测方案_R1.1.md
- reports/E5/E5_R1.1_勘误说明.md

边界：
- 本文件只新增测试，不修改生产代码或既有测试。
- 使用真实 ChatListLoader、SearchWorker、SearchPage 和真实 QThread.start()。
- 本轮不运行；只允许后续架构负责人批准后执行。
- 测试 67、68、70 不在本文件内实施。

运行方式（获得批准后）：
    python .\\_test_e5_fake_integration.py
"""
import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"

import sys
import threading
import traceback
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QDate, QElapsedTimer, QThread
from PySide6.QtWidgets import QApplication

from search import search_all_chats

from gui.data_source.fake import (
    FakeChatDataSource,
    FakeIsolatedDataSourceFactory,
    FakeSharedDataSourceFactory,
)

from gui.workers.chat_list_loader import ChatListLoader
from gui.workers.search_worker import SearchWorker
from gui.pages.search_page import (
    SearchPage,
    READY,
    READY_WITH_ANOMALIES,
)

APP = QApplication.instance() or QApplication([])
MAIN_IDENT = threading.get_ident()


def current_thread_name():
    """读取真实执行线程的 Qt objectName；不在代理中人为指定。"""
    return QThread.currentThread().objectName()

WAIT_THREAD_MS = 5000
WAIT_EVENT_MS = 5000
WAIT_BARRIER_S = 10

FATAL_KEEPALIVE = []
FATAL_KEEPALIVE_LOCK = threading.RLock()


def retain_fatal_resources(label, page=None, loader=None, worker=None,
                           factory=None, release=None, barrier=None,
                           thread=None):
    """线程未收口时保留对象引用，避免局部变量退出后失去保护。"""
    with FATAL_KEEPALIVE_LOCK:
        if any(item.get("label") == label for item in FATAL_KEEPALIVE):
            return
        item = {
            "label": label,
            "page": page,
            "loader": loader,
            "worker": worker,
            "factory": factory,
            "release": release,
            "barrier": barrier,
            "thread": thread,
        }
        FATAL_KEEPALIVE.append(item)
        print(
            "  FATAL KEEPALIVE %s page=%r loader=%r worker=%r "
            "factory=%r release=%r barrier=%r thread=%r"
            % (label, page, loader, worker, factory, release, barrier, thread)
        )


# ---------------------------------------------------------------------------
# 统一断言与用例统计
# ---------------------------------------------------------------------------
class CaseStats:
    """单个测试用例的独立统计；普通失败继续，线程未收口则终止后续用例。"""

    def __init__(self, name):
        self.name = name
        self.passed = 0
        self.failed = 0
        self.fatal = False

    def check(self, label, cond, detail=""):
        if bool(cond):
            self.passed += 1
            print("  OK  %s %s" % (self.name, label))
        else:
            self.failed += 1
            print("  FAIL %s %s  %s" % (self.name, label, detail))

    def fatal_check(self, label, detail=""):
        """线程/资源未收口：记录失败并阻止后续用例。"""
        self.fatal = True
        self.check(label, False, detail)


def run_case(name, fn, results):
    stats = CaseStats(name)
    print("\n[%s]" % name)
    try:
        fn(stats)
    except Exception:
        traceback.print_exc()
        stats.check("CASE-EXCEPTION", False, "用例抛出未处理异常，详见 traceback")
        stats.fatal = True
    results.append(stats)
    return stats


# ---------------------------------------------------------------------------
# 测试夹具：与 _test_data_source_e1.py 的 RAW_CHATS 完全同口径
# ---------------------------------------------------------------------------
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
EXPECTED_FIELDS = (
    "invalid_records",
    "invalid_username",
    "duplicate_username",
    "invalid_name",
    "invalid_message_count",
)
EXPECTED_COUNTS = (1, 2, 2, 2, 4)


def _msg(local_id, content="hit"):
    return {
        "local_id": local_id,
        "shard": "s.db",
        "type": "text",
        "content": content,
        "sender_username": "tester",
        "create_time": 1700000000 + local_id,
    }


MESSAGES_69 = {u: [_msg(i, "hit")] for i, u in enumerate(
    ("u1", "u2", "u3", "u4", "u5", "u6", "u7"), start=1)}
MESSAGES_69["u8"] = []

# 71 的双会话夹具；两个会话各一条命中消息。
RAW_TWO = [
    {"username": "u1", "name": "会话一", "message_count": 1},
    {"username": "u2", "name": "会话二", "message_count": 1},
]
MESSAGES_TWO = {
    "u1": [_msg(101)],
    "u2": [_msg(102)],
}


# ---------------------------------------------------------------------------
# 线程安全调用记录
# ---------------------------------------------------------------------------
class CallRecorder:
    """记录 create、方法调用、属性访问的线程与顺序，不把属性读取算作方法调用。"""

    METHOD_NAMES = {
        "list_message_chats",
        "list_message_chats_with_diagnostics",
        "get_messages",
        "close",
    }

    def __init__(self):
        self.lock = threading.RLock()
        self._seq = 0
        self.events = []
        self.method_counts = Counter()
        self.attr_counts = Counter()
        self.attr_events = []

    def _next_seq(self):
        self._seq += 1
        return self._seq

    def record_create(self, source_id):
        tid = threading.get_ident()
        tname = current_thread_name()
        with self.lock:
            self.events.append({
                "event_name": "create",
                "thread": tid,
                "thread_name": tname,
                "source_id": source_id,
                "seq": self._next_seq(),
            })

    def record_method(self, name, source_id, arg=None):
        tid = threading.get_ident()
        tname = current_thread_name()
        with self.lock:
            self.method_counts[name] += 1
            self.events.append({
                "event_name": name,
                "thread": tid,
                "thread_name": tname,
                "source_id": source_id,
                "arg": arg,
                "seq": self._next_seq(),
            })

    def record_attr(self, name, source_id):
        tid = threading.get_ident()
        tname = current_thread_name()
        with self.lock:
            self.attr_counts[name] += 1
            self.attr_events.append({
                "event_name": "attr",
                "name": name,
                "thread": tid,
                "thread_name": tname,
                "source_id": source_id,
                "seq": self._next_seq(),
            })

    def snapshot_events(self):
        with self.lock:
            return list(self.events)

    def snapshot_attr_events(self):
        with self.lock:
            return list(self.attr_events)

    def count(self, name):
        with self.lock:
            return self.method_counts[name]


def events_for(recorder, source_id, method_names=None, include_create=False,
               include_close=False):
    names = set(method_names or ())
    if include_create:
        names.add("create")
    if include_close:
        names.add("close")
    return [
        e for e in recorder.snapshot_events()
        if e.get("source_id") == source_id and e.get("event_name") in names
    ]


def method_events_for(recorder, source_id):
    return events_for(
        recorder, source_id,
        method_names=CallRecorder.METHOD_NAMES,
        include_create=False,
        include_close=False,
    )


def close_events_for(recorder, source_id):
    return events_for(recorder, source_id, {"close"})


def create_events_for(recorder, source_id):
    return events_for(recorder, source_id, {"create"})


def create_thread_for(recorder, source_id):
    events = create_events_for(recorder, source_id)
    if len(events) != 1:
        return None
    return events[0]["thread"]


def attr_events_for(recorder, source_id, name):
    return [
        e for e in recorder.snapshot_attr_events()
        if e.get("source_id") == source_id and e.get("name") == name
    ]


def sequence_for(recorder, source_id):
    names = {"create", "list_message_chats",
             "list_message_chats_with_diagnostics", "get_messages", "close"}
    events = events_for(recorder, source_id, names, include_create=False,
                        include_close=False)
    return [e["event_name"] for e in sorted(events, key=lambda x: x["seq"])]


class SignalLog:
    """线程安全的业务信号 / QThread.finished 记录。"""

    def __init__(self):
        self.lock = threading.RLock()
        self.counts = Counter()
        self.events = []
        self.payloads = []

    def add(self, name, **payload):
        with self.lock:
            self.counts[name] += 1
            self.events.append((name, payload))
            self.payloads.append((name, payload))

    def count(self, name):
        with self.lock:
            return self.counts[name]

    def values(self, name):
        with self.lock:
            return [p for n, p in self.payloads if n == name]


def signal_names(log):
    with log.lock:
        return [name for name, _payload in log.events]


def signal_index(log, name):
    names = signal_names(log)
    if name not in names:
        return -1
    return names.index(name)


def signal_before(log, earlier, later):
    """业务信号 earlier 必须实际发生，且严格早于 QThread.finished。"""
    return signal_index(log, earlier) >= 0 and signal_index(log, later) >= 0 \
        and signal_index(log, earlier) < signal_index(log, later)


# ---------------------------------------------------------------------------
# 数据源代理：真实 Fake 在内部，代理只记录并转发
# ---------------------------------------------------------------------------
class TrackingSourceBase:
    """普通/诊断/消息接口的记录代理；属性访问与方法调用分开统计。"""

    def __init__(self, inner, recorder):
        self._inner = inner
        self._recorder = recorder
        self._source_id = id(inner)
        self.empty_users = []

    @property
    def source_id(self):
        return self._source_id

    @property
    def recorder(self):
        return self._recorder

    @property
    def list_message_chats(self):
        self._recorder.record_attr("list_message_chats", self._source_id)
        return self._list_message_chats_impl

    def _list_message_chats_impl(self):
        self._recorder.record_method("list_message_chats", self._source_id)
        return self._inner.list_message_chats()

    @property
    def list_message_chats_with_diagnostics(self):
        self._recorder.record_attr(
            "list_message_chats_with_diagnostics", self._source_id)
        return self._list_message_chats_with_diagnostics_impl

    def _list_message_chats_with_diagnostics_impl(self):
        self._recorder.record_method(
            "list_message_chats_with_diagnostics", self._source_id)
        return self._inner.list_message_chats_with_diagnostics()

    @property
    def get_messages(self):
        self._recorder.record_attr("get_messages", self._source_id)
        return self._get_messages_impl

    def _get_messages_impl(self, user, limit=20, offset=0):
        self._recorder.record_method("get_messages", self._source_id, arg=user)
        result = self._inner.get_messages(user, limit=limit, offset=offset)
        if not result:
            with self._recorder.lock:
                self.empty_users.append(user)
        return result


class TrackingClosableSource(TrackingSourceBase):
    """隔离场景代理：额外实现并记录 close。"""

    def close(self):
        self._recorder.record_method("close", self._source_id)
        close_method = getattr(self._inner, "close", None)
        if callable(close_method):
            close_method()


class TrackingSearchSource(TrackingSourceBase):
    """测试 69 路径 B 的纯搜索代理；不提供 close。"""


class TrackingSharedSource(TrackingSourceBase):
    """共享场景代理；必须不提供 close，也不能通过 __getattr__ 暴露底层 close。"""


class BlockingTrackingSource(TrackingClosableSource):
    """在指定接口阻塞的真实代理；release.wait 带超时。"""

    def __init__(self, inner, recorder, block_attr, entered, release):
        super().__init__(inner, recorder)
        self._block_attr = block_attr
        self._entered = entered
        self._release = release

    def _block(self, attr):
        if self._block_attr != attr:
            return
        self._entered.set()
        if not self._release.wait(WAIT_EVENT_MS / 1000.0):
            raise RuntimeError("blocking source release timeout: %s" % attr)

    def _list_message_chats_with_diagnostics_impl(self):
        self._recorder.record_method(
            "list_message_chats_with_diagnostics", self._source_id)
        self._block("diag")
        return self._inner.list_message_chats_with_diagnostics()

    def _get_messages_impl(self, user, limit=20, offset=0):
        self._recorder.record_method("get_messages", self._source_id, arg=user)
        self._block("get")
        result = self._inner.get_messages(user, limit=limit, offset=offset)
        if not result:
            with self._recorder.lock:
                self.empty_users.append(user)
        return result


class TrackingIsolatedFactory:
    """真实 FakeIsolatedDataSourceFactory 外层的记录工厂。"""

    def __init__(self, raw_chats, messages, barrier=None):
        self._inner = FakeIsolatedDataSourceFactory(raw_chats, messages)
        self._recorder = CallRecorder()
        self._lock = threading.RLock()
        self._barrier = barrier
        self.create_calls = 0
        self.create_threads = []
        self.create_ids = []
        self.sources = []

    @property
    def share_policy(self):
        return self._inner.share_policy

    @property
    def recorder(self):
        return self._recorder

    def create(self):
        tid = threading.get_ident()
        with self._lock:
            self.create_calls += 1
            self.create_threads.append(tid)
        ds = self._inner.create()
        source = TrackingClosableSource(ds, self._recorder)
        with self._lock:
            self.create_ids.append(id(ds))
            self.sources.append(source)
        self._recorder.record_create(id(ds))
        if self._barrier is not None:
            self._barrier.wait(timeout=WAIT_BARRIER_S)
        return source


class TrackingSharedFactory:
    """真实 FakeSharedDataSourceFactory 外层的记录工厂。

    P0-1：第一次 create 创建唯一代理解析并缓存；后续 create 必须验证内层
    仍是同一个共享实例，并返回同一个代理对象，避免每次新建代理。
    """

    def __init__(self, raw_chats, messages, barrier=None):
        self._inner = FakeSharedDataSourceFactory(raw_chats, messages)
        self._recorder = CallRecorder()
        self._lock = threading.RLock()
        self._barrier = barrier
        self._cached_source = None
        self._shared_source_id = None
        self.create_calls = 0
        self.create_threads = []
        self.create_ids = []
        self.sources = []

    @property
    def share_policy(self):
        return self._inner.share_policy

    @property
    def recorder(self):
        return self._recorder

    def create(self):
        tid = threading.get_ident()
        with self._lock:
            self.create_calls += 1
            self.create_threads.append(tid)
            # 内层共享工厂只创建一个实例；代理只创建一次并缓存。
            ds = self._inner.create()
            if self._cached_source is None:
                self._shared_source_id = id(ds)
                self._cached_source = TrackingSharedSource(ds, self._recorder)
            else:
                if id(ds) != self._shared_source_id:
                    raise RuntimeError(
                        "共享工厂返回了不同实例：%r != %r" % (
                            id(ds), self._shared_source_id))
            self.create_ids.append(id(ds))
            # 保留两次 create 的槽位，但两个槽位必须指向同一个代理对象。
            self.sources.append(self._cached_source)
            self._recorder.record_create(id(ds))
            source = self._cached_source
        if self._barrier is not None:
            self._barrier.wait(timeout=WAIT_BARRIER_S)
        return source


class BlockingInstrumentedFactory:
    """页面测试工厂。

    mode="loader"：第一次（Loader）返回诊断接口阻塞源。
    mode="worker"：第一次（Loader）非阻塞；第二次（Worker）阻塞 get_messages。
    """

    def __init__(self, raw_chats, messages, mode, entered, release):
        self._inner = FakeIsolatedDataSourceFactory(raw_chats, messages)
        self._recorder = CallRecorder()
        self._lock = threading.RLock()
        self._mode = mode
        self._entered = entered
        self._release = release
        self.create_calls = 0
        self.create_threads = []
        self.create_ids = []
        self.sources = []

    @property
    def recorder(self):
        return self._recorder

    def create(self):
        tid = threading.get_ident()
        with self._lock:
            self.create_calls += 1
            self.create_threads.append(tid)
        ds = self._inner.create()
        if self._mode == "loader":
            block_attr = "diag"
        elif self._mode == "worker" and self.create_calls == 2:
            block_attr = "get"
        else:
            block_attr = None
        source = BlockingTrackingSource(
            ds, self._recorder, block_attr, self._entered, self._release)
        with self._lock:
            self.create_ids.append(id(ds))
            self.sources.append(source)
        self._recorder.record_create(id(ds))
        return source


# ---------------------------------------------------------------------------
# 等待、清理辅助
# ---------------------------------------------------------------------------
def process_events():
    APP.processEvents()


def wait_until(predicate, timeout_ms=WAIT_THREAD_MS, label="condition"):
    """有界等待 Qt 条件；不使用固定 sleep。"""
    timer = QElapsedTimer()
    timer.start()
    while timer.elapsed() < timeout_ms:
        process_events()
        if predicate():
            return True
    process_events()
    print("  WARN wait timeout: %s" % label)
    return bool(predicate())


def wait_qthread(thread, timeout_ms=WAIT_THREAD_MS, label="thread"):
    if thread is None:
        print("  WARN wait_qthread: %s is None" % label)
        return False
    try:
        ok = bool(thread.wait(timeout_ms))
    except RuntimeError:
        return False
    process_events()
    if not ok:
        print("  WARN wait_qthread timeout: %s" % label)
    return ok


def cleanup_thread(thread, stats, label, timeout_ms=WAIT_THREAD_MS):
    """有界收口线程；任何未知状态都不得报告为安全成功。"""
    if thread is None:
        return True
    try:
        running = bool(thread.isRunning())
    except RuntimeError as exc:
        stats.fatal_check(
            label + "-STATE",
            "无法读取 QThread 状态：%s: %s" % (type(exc).__name__, exc),
        )
        return False

    if running:
        try:
            thread.cancel()
        except Exception as exc:
            stats.check(
                label + "-CANCEL",
                False,
                "cancel 异常：%s: %s" % (type(exc).__name__, exc),
            )
        try:
            ended = bool(thread.wait(timeout_ms))
        except RuntimeError as exc:
            stats.fatal_check(
                label + "-WAIT",
                "等待线程异常：%s: %s" % (type(exc).__name__, exc),
            )
            return False
        if not ended:
            stats.fatal_check(
                label + "-WAIT",
                "线程在 %d ms 内仍未结束，保留对象引用并停止后续用例"
                % timeout_ms,
            )
            return False
    else:
        try:
            ended = bool(thread.wait(timeout_ms))
        except RuntimeError as exc:
            stats.fatal_check(
                label + "-WAIT",
                "非运行线程等待异常：%s: %s" % (type(exc).__name__, exc),
            )
            return False
        if not ended:
            stats.fatal_check(
                label + "-WAIT",
                "非运行线程 wait(%d ms) 未返回 True，无法确认自然结束"
                % timeout_ms,
            )
            return False

    process_events()
    try:
        thread.deleteLater()
    except RuntimeError as exc:
        stats.fatal_check(
            label + "-DELETE",
            "deleteLater 异常，QThread 对象状态未知：%s: %s"
            % (type(exc).__name__, exc),
        )
        return False
    return True


def confirm_saved_page_thread(thread, page_thread, stats, label, wait_ok):
    """用保存的线程引用核验页面线程，不在页面仍持有时提前销毁。"""
    if thread is None:
        stats.check(
            label + "-REF",
            False,
            "保存的线程引用为空，无法确认自然结束",
        )
        return False
    if page_thread is not None and page_thread is not thread:
        stats.fatal_check(
            label + "-MISMATCH",
            "页面线程引用与保存引用不是同一对象，状态不明",
        )
        return False
    if page_thread is thread:
        # 页面仍持有该 QThread：这里只核验收口证据，不调用 deleteLater。
        if not wait_ok:
            stats.fatal_check(
                label + "-OWNED",
                "页面仍持有线程且没有已完成的有界 wait 证据",
            )
            return False
        return True
    if wait_ok:
        # 页面已清空引用；保存引用此前已通过有界 wait 确认结束。
        return True
    # 页面已清空引用但没有 wait 证据，只能对保存引用做严格收口。
    return cleanup_thread(thread, stats, label)


def wide_dates(page):
    page.start_date.setDate(QDate(2020, 1, 1))
    page.end_date.setDate(QDate(2030, 1, 1))


def wait_page_ready(page, timeout_ms=WAIT_THREAD_MS):
    return wait_until(
        lambda: page._loader is None
        and page._state in (READY, READY_WITH_ANOMALIES),
        timeout_ms=timeout_ms,
        label="SearchPage READY",
    )


def wait_page_idle(page, timeout_ms=WAIT_THREAD_MS):
    return wait_until(
        page.is_background_idle,
        timeout_ms=timeout_ms,
        label="SearchPage idle",
    )


def diag_counts(diag):
    return tuple(getattr(diag, name, None) for name in EXPECTED_FIELDS)


def calls_in_thread(events, thread_ident):
    return [e for e in events if e.get("thread") == thread_ident]


# ---------------------------------------------------------------------------
# 测试 69：数据范围一致性
# ---------------------------------------------------------------------------
def test_t69_data_scope(stats):
    loader = None
    loader_source = None
    loader_sid = None
    loader_tid = None
    loader_cleanup_ok = True
    logs = SignalLog()
    try:
        factory = TrackingIsolatedFactory(RAW_CHATS, MESSAGES_69)
        loader = ChatListLoader(factory)
        loader.chats_ready.connect(
            lambda chats, diagnostics: logs.add(
                "chats_ready", chats=chats, diagnostics=diagnostics))
        loader.load_failed.connect(lambda err: logs.add("load_failed", err=err))
        loader.finished.connect(lambda: logs.add("finished"))
        loader.start()
        wait_ok = wait_qthread(loader, label="69 Loader")
        process_events()

        if factory.sources:
            loader_source = factory.sources[0]
            loader_sid = loader_source.source_id
        if factory.create_threads:
            loader_tid = factory.create_threads[0]

        chats_values = logs.values("chats_ready")
        chats = chats_values[-1]["chats"] if chats_values else None
        diagnostics = chats_values[-1]["diagnostics"] if chats_values else None
        adapter = diagnostics.get("adapter") if isinstance(diagnostics, dict) else None
        loader_diag = diagnostics.get("loader") if isinstance(diagnostics, dict) else None
        loader_users = {c.get("username") for c in (chats or [])}

        stats.check("69A-1",
                    logs.count("finished") == 1
                    and not loader.isRunning()
                    and factory.create_calls == 1,
                    "finished=%s running=%s create=%s" % (
                        logs.count("finished"), loader.isRunning(),
                        factory.create_calls))
        stats.check("69A-2", wait_ok, "QThread.wait(ms) 未返回 True")
        stats.check("69A-3", logs.count("chats_ready") == 1,
                    "chats_ready=%s" % logs.count("chats_ready"))
        stats.check("69A-4", logs.count("load_failed") == 0,
                    "load_failed=%s" % logs.count("load_failed"))
        stats.check("69A-5", loader_users == EXPECTED_USERS,
                    "loader_users=%r" % loader_users)
        stats.check("69A-6",
                    loader_source is not None
                    and loader_source.recorder.count(
                        "list_message_chats_with_diagnostics") == 1,
                    "diag_calls 不是 1")
        stats.check("69A-7",
                    loader_source is not None
                    and loader_source.recorder.count("list_message_chats") == 0,
                    "plain_calls 不是 0")
        stats.check("69A-8",
                    adapter is not None
                    and diag_counts(adapter) == EXPECTED_COUNTS
                    and adapter.total == 11,
                    "adapter=%r total=%r" % (
                        diag_counts(adapter) if adapter else None,
                        getattr(adapter, "total", None)))
        stats.check("69A-9",
                    loader_diag is not None
                    and diag_counts(loader_diag) == (0, 0, 0, 0, 0)
                    and loader_diag.total == 0,
                    "loader_diag=%r total=%r" % (
                        diag_counts(loader_diag) if loader_diag else None, getattr(loader_diag, "total", None)))
        stats.check("69A-10",
                    isinstance(diagnostics, dict)
                    and diagnostics.get("total_anomalies") == 11,
                    "total_anomalies=%r" % (
                        diagnostics.get("total_anomalies")
                        if isinstance(diagnostics, dict) else None))
    finally:
        loader_cleanup_ok = cleanup_thread(
            loader, stats, "69A-CLEANUP-LOADER")
    if not loader_cleanup_ok:
        # 线程未收口时不得继续执行同一用例的路径 B。
        retain_fatal_resources("69A", loader=loader, factory=factory)
        return

    # 路径 B：同一份 RAW_CHATS / MESSAGES，直接搜索，不经过 SearchWorker。
    source = TrackingSearchSource(
        FakeChatDataSource(RAW_CHATS, MESSAGES_69), CallRecorder())
    result = search_all_chats(source, "hit", chats=None)
    # 正常命中会话不会进入 empty_users；从方法调用参数读取真实的 username。
    with source.recorder.lock:
        get_events = [
            e for e in source.recorder.snapshot_events()
            if e.get("source_id") == source.source_id
            and e.get("event_name") == "get_messages"
        ]
    search_get_users = [e.get("arg") for e in get_events]
    get_counter = Counter(search_get_users)
    result_username_field = all(
        isinstance(item, dict) and "username" in item
        for item in result.get("results", [])
    )
    hit_users = [item.get("username") for item in result.get("results", [])]
    hit_counter = Counter(hit_users)

    stats.check("69B-1", source.recorder.count("list_message_chats") == 1,
                "list_calls=%s" % source.recorder.count("list_message_chats"))
    stats.check("69B-2", set(search_get_users) == EXPECTED_USERS,
                "search_users=%r" % set(search_get_users))
    stats.check("69B-3",
                len(search_get_users) == 8
                and all(get_counter[u] == 1 for u in EXPECTED_USERS),
                "get_counter=%r" % get_counter)
    stats.check("69B-4", set(search_get_users) == loader_users,
                "search=%r loader=%r" % (set(search_get_users), loader_users))
    stats.check("69B-5",
                # 依据 search.py：search_in_chat 对每条实际消息 scanned += 1，
                # search_all_chats 对 8 个会话求和；u1—u7 各 1 条消息，u8 为空。
                result.get("matched") == 7
                and result.get("scanned") == 7,
                "matched=%r scanned=%r" % (
                    result.get("matched"), result.get("scanned")))
    stats.check("69B-6", result_username_field,
                "results 中存在缺少 username 的项")
    stats.check("69B-7", set(hit_users) == {"u1", "u2", "u3", "u4", "u5", "u6", "u7"},
                "hit_users=%r" % set(hit_users))
    stats.check("69B-8",
                hit_counter["u1"] == 1 and hit_counter["u2"] == 1
                and hit_counter["u3"] == 1 and hit_counter["u4"] == 1
                and hit_counter["u5"] == 1 and hit_counter["u6"] == 1
                and hit_counter["u7"] == 1,
                "hit_counter=%r" % hit_counter)
    stats.check("69B-9",
                "u8" in search_get_users
                and source.empty_users.count("u8") == 1
                and "u8" not in hit_users,
                "u8 访问/空结果/命中状态不符合预期")
    stats.check("69B-10", result.get("failed_chats") == [],
                "failed_chats=%r" % result.get("failed_chats"))
    stats.check("69B-11", result.get("partial") is False,
                "partial=%r" % result.get("partial"))
    stats.check("69B-12", result.get("cancelled") is False,
                "cancelled=%r" % result.get("cancelled"))
    stats.check("69B-13", result.get("error") is None,
                "error=%r" % result.get("error"))


# ---------------------------------------------------------------------------
# 测试 71-A：真实双线程隔离工厂
# ---------------------------------------------------------------------------
def test_t71_isolated_success(stats):
    barrier = threading.Barrier(2, timeout=WAIT_BARRIER_S)
    factory = TrackingIsolatedFactory(RAW_TWO, MESSAGES_TWO, barrier=barrier)
    loader = ChatListLoader(factory)
    worker = SearchWorker("hit", None, data_source_factory=factory)
    loader_logs = SignalLog()
    worker_logs = SignalLog()
    loader.chats_ready.connect(
        lambda chats, diagnostics: loader_logs.add(
            "chats_ready", chats=chats, diagnostics=diagnostics))
    loader.load_failed.connect(lambda err: loader_logs.add("load_failed", err=err))
    loader.finished.connect(lambda: loader_logs.add("finished"))
    worker.finished_ok.connect(lambda result: worker_logs.add(
        "finished_ok", result=result))
    worker.failed.connect(lambda err: worker_logs.add("failed", err=err))
    worker.cancelled.connect(lambda: worker_logs.add("cancelled"))
    worker.progress.connect(lambda cur, total: worker_logs.add(
        "progress", cur=cur, total=total))
    worker.finished.connect(lambda: worker_logs.add("finished"))

    wait_loader = wait_worker = False
    loader_source = worker_source = None
    loader_sid = worker_sid = None
    loader_tid = worker_tid = None
    rec = factory.recorder
    try:
        loader.start()
        worker.start()
        wait_loader = wait_qthread(loader, label="71A Loader")
        wait_worker = wait_qthread(worker, label="71A Worker")
        process_events()

        if factory.sources:
            sources = list(factory.sources)
            rec = factory.recorder
            loader_source = next(
                (s for s in sources
                 if events_for(rec, s.source_id,
                               {"list_message_chats_with_diagnostics"})),
                None,
            )
            worker_source = next(
                (s for s in sources if s is not loader_source),
                None,
            )
        if loader_source is not None:
            loader_sid = loader_source.source_id
        if worker_source is not None:
            worker_sid = worker_source.source_id
        create_ids = list(factory.create_ids)
        rec = factory.recorder
        loader_create_events = (
            create_events_for(rec, loader_sid) if loader_sid is not None else [])
        worker_create_events = (
            create_events_for(rec, worker_sid) if worker_sid is not None else [])
        # P0-2：create 线程只从 create 事件读取，不从业务方法线程反推。
        loader_tid = (loader_create_events[0]["thread"]
                      if len(loader_create_events) == 1 else None)
        worker_tid = (worker_create_events[0]["thread"]
                      if len(worker_create_events) == 1 else None)
        create_threads = [e["thread"] for e in
                          (loader_create_events + worker_create_events)]

        stats.check(
            "71A-1",
            loader_source is not None
            and factory.create_calls == 2
            and len(factory.sources) == 2
            and len(loader_create_events) == 1
            and len(events_for(rec, loader_sid,
                               {"list_message_chats_with_diagnostics"})) == 1,
            "create_calls=%s sources=%s loader_create=%s" % (
                factory.create_calls, len(factory.sources),
                len(loader_create_events)),
        )
        stats.check(
            "71A-2",
            worker_source is not None and len(worker_create_events) == 1,
            "Worker 数据源缺失或 create 次数不是一次",
        )
        stats.check("71A-3", len(set(create_ids)) == 2,
                    "create_ids=%r" % create_ids)
        stats.check("71A-4",
                    len(create_threads) == 2 and len(set(create_threads)) == 2,
                    "create_threads=%r" % create_threads)
        stats.check("71A-5",
                    bool(create_threads)
                    and all(tid != MAIN_IDENT for tid in create_threads),
                    "create_threads 含主线程 %r" % create_threads)

        loader_calls = method_events_for(rec, loader_sid) if loader_sid else []
        worker_calls = method_events_for(rec, worker_sid) if worker_sid else []
        stats.check(
            "71A-6",
            loader_tid is not None and bool(loader_calls)
            and all(e["thread"] == loader_tid for e in loader_calls),
            "loader_calls=%r" % loader_calls,
        )
        stats.check(
            "71A-7",
            loader_source is not None
            and len(events_for(rec, loader_sid,
                               {"list_message_chats_with_diagnostics"})) == 1
            and len(events_for(rec, loader_sid, {"list_message_chats"})) == 0,
            "loader diag/plain 次数不符",
        )
        stats.check(
            "71A-8",
            worker_tid is not None and bool(worker_calls)
            and all(e["thread"] == worker_tid for e in worker_calls),
            "worker_calls=%r" % worker_calls,
        )
        stats.check(
            "71A-9",
            len(events_for(rec, worker_sid, {"list_message_chats"})) >= 1,
            "worker plain 调用次数不足",
        )
        stats.check(
            "71A-10",
            loader_sid is not None and worker_tid is not None
            and not calls_in_thread(method_events_for(rec, loader_sid), worker_tid),
            "Loader 数据源被 Worker 线程调用",
        )
        stats.check(
            "71A-11",
            worker_sid is not None and loader_tid is not None
            and not calls_in_thread(method_events_for(rec, worker_sid), loader_tid),
            "Worker 数据源被 Loader 线程调用",
        )
        loader_close = close_events_for(rec, loader_sid) if loader_sid else []
        worker_close = close_events_for(rec, worker_sid) if worker_sid else []
        stats.check(
            "71A-12",
            len(loader_close) == 1 and len(worker_close) == 1,
            "loader_close=%s worker_close=%s" % (
                len(loader_close), len(worker_close)),
        )
        stats.check(
            "71A-13",
            len(loader_close) == 1 and len(worker_close) == 1
            and loader_close[0]["thread"] == loader_tid
            and worker_close[0]["thread"] == worker_tid,
            "close 线程不符",
        )

        def seq_ok(sid):
            seq = sequence_for(rec, sid)
            return (bool(seq) and seq[0] == "create" and seq[-1] == "close"
                    and any(name in seq for name in (
                        "list_message_chats",
                        "list_message_chats_with_diagnostics",
                        "get_messages",
                    )))

        stats.check("71A-14",
                    seq_ok(loader_sid) and seq_ok(worker_sid),
                    "loader_seq=%r worker_seq=%r" % (
                        sequence_for(rec, loader_sid) if loader_sid else None,
                        sequence_for(rec, worker_sid) if worker_sid else None))
        stats.check(
            "71A-15",
            loader_logs.count("chats_ready") == 1
            and loader_logs.count("load_failed") == 0,
            "loader signals chats_ready=%s load_failed=%s" % (
                loader_logs.count("chats_ready"),
                loader_logs.count("load_failed")),
        )
        stats.check(
            "71A-16",
            worker_logs.count("finished_ok") == 1
            and worker_logs.count("failed") == 0
            and worker_logs.count("cancelled") == 0,
            "worker signals finished_ok=%s failed=%s cancelled=%s" % (
                worker_logs.count("finished_ok"),
                worker_logs.count("failed"),
                worker_logs.count("cancelled")),
        )
        stats.check(
            "71A-17",
            loader_logs.count("finished") == 1
            and worker_logs.count("finished") == 1,
            "finished loader=%s worker=%s" % (
                loader_logs.count("finished"), worker_logs.count("finished")),
        )
        stats.check("71A-18", wait_loader and wait_worker, "QThread.wait(ms) 未全部返回 True")
        stats.check("71A-19",
                    wait_loader and wait_worker
                    and loader.isFinished() and worker.isFinished(),
                    "线程未以 wait/自然结束收口")
        stats.check("71A-20",
                    not barrier.broken and wait_loader and wait_worker,
                    "Barrier 仍有未释放等待")
        stats.check("71A-21",
                    signal_before(loader_logs, "chats_ready", "finished"),
                    "Loader chats_ready 未先于 QThread.finished")
        stats.check("71A-22",
                    signal_before(worker_logs, "finished_ok", "finished"),
                    "Worker finished_ok 未先于 QThread.finished")
    finally:
        barrier.abort()
        loader_cleanup_ok = cleanup_thread(
            loader, stats, "71A-CLEANUP-LOADER")
        worker_cleanup_ok = cleanup_thread(
            worker, stats, "71A-CLEANUP-WORKER")
        if not (loader_cleanup_ok and worker_cleanup_ok):
            retain_fatal_resources(
                "71A", loader=loader, worker=worker,
                factory=factory, barrier=barrier)


# ---------------------------------------------------------------------------
# 测试 71-B：真实双线程共享工厂例外
# ---------------------------------------------------------------------------
def test_t71_shared_success(stats):
    barrier = threading.Barrier(2, timeout=WAIT_BARRIER_S)
    factory = TrackingSharedFactory(RAW_TWO, MESSAGES_TWO, barrier=barrier)
    loader = ChatListLoader(factory)
    worker = SearchWorker("hit", None, data_source_factory=factory)
    loader_thread_name = "E5_71B_LOADER"
    worker_thread_name = "E5_71B_WORKER"
    loader.setObjectName(loader_thread_name)
    worker.setObjectName(worker_thread_name)
    loader_logs = SignalLog()
    worker_logs = SignalLog()
    loader.chats_ready.connect(
        lambda chats, diagnostics: loader_logs.add(
            "chats_ready", chats=chats, diagnostics=diagnostics))
    loader.load_failed.connect(lambda err: loader_logs.add("load_failed", err=err))
    loader.finished.connect(lambda: loader_logs.add("finished"))
    worker.finished_ok.connect(lambda result: worker_logs.add(
        "finished_ok", result=result))
    worker.failed.connect(lambda err: worker_logs.add("failed", err=err))
    worker.cancelled.connect(lambda: worker_logs.add("cancelled"))
    worker.progress.connect(lambda cur, total: worker_logs.add(
        "progress", cur=cur, total=total))
    worker.finished.connect(lambda: worker_logs.add("finished"))

    wait_loader = wait_worker = False
    loader_source = worker_source = None
    loader_sid = worker_sid = None
    loader_tid = worker_tid = None
    rec = factory.recorder
    ids = []
    try:
        loader.start()
        worker.start()
        wait_loader = wait_qthread(loader, label="71B Loader")
        wait_worker = wait_qthread(worker, label="71B Worker")
        process_events()

        if factory.sources:
            loader_source = factory.sources[0]
        if len(factory.sources) > 1:
            worker_source = factory.sources[1]
        ids = list(factory.create_ids)
        loader_sid = loader_source.source_id if loader_source else None
        worker_sid = worker_source.source_id if worker_source else None
        # P0-1：共享场景的两个 sources 槽位必须是同一个代理引用。
        shared_sid = loader_sid
        create_events = (
            create_events_for(rec, shared_sid) if shared_sid is not None else [])
        create_threads = [e["thread"] for e in create_events]
        loader_create_events = [
            e for e in create_events
            if e.get("thread_name") == loader_thread_name
        ]
        worker_create_events = [
            e for e in create_events
            if e.get("thread_name") == worker_thread_name
        ]
        diag_events = events_for(
            rec, shared_sid, {"list_message_chats_with_diagnostics"})
        plain_events = events_for(rec, shared_sid, {"list_message_chats"})
        worker_get = events_for(rec, shared_sid, {"get_messages"})
        # 共享对象 source_id 相同：角色名称与线程 ID 必须同时交叉核对。
        loader_tid = (loader_create_events[0]["thread"]
                      if len(loader_create_events) == 1 else None)
        worker_tid = (worker_create_events[0]["thread"]
                      if len(worker_create_events) == 1 else None)
        diag_tid = diag_events[0]["thread"] if len(diag_events) == 1 else None
        plain_tid = plain_events[0]["thread"] if len(plain_events) == 1 else None
        all_business = method_events_for(rec, shared_sid)
        create_set = set(create_threads)

        stats.check("71B-1",
                    factory.share_policy == "shared"
                    and factory.create_calls == 2
                    and loader_source is not None,
                    "share_policy=%r create_calls=%s" % (
                        factory.share_policy, factory.create_calls))
        stats.check("71B-2", factory.create_calls == 2 and worker_source is not None,
                    "create_calls=%s" % factory.create_calls)
        stats.check("71B-3", len(ids) == 2 and ids[0] == ids[1],
                    "create_ids=%r" % ids)
        stats.check("71B-4",
                    len(create_threads) == 2 and len(create_set) == 2,
                    "create_threads=%r" % create_threads)
        stats.check("71B-5",
                    bool(create_threads)
                    and all(tid != MAIN_IDENT for tid in create_threads),
                    "create_threads 含主线程")
        stats.check("71B-6",
                    rec.count("list_message_chats_with_diagnostics") == 1
                    and len(diag_events) == 1
                    and diag_tid == loader_tid
                    and diag_events[0].get("thread_name") == loader_thread_name,
                    "Loader 诊断列表次数/线程/名称未与 create 对应")
        stats.check("71B-7",
                    len(plain_events) == 1
                    and plain_tid == worker_tid
                    and plain_events[0].get("thread_name") == worker_thread_name,
                    "plain_events=%r" % plain_events)
        stats.check("71B-8",
                    bool(worker_get)
                    and worker_tid is not None
                    and all(e["thread"] == worker_tid for e in worker_get)
                    and all(e.get("thread_name") == worker_thread_name
                            for e in worker_get),
                    "worker_get=%r" % worker_get)
        stats.check("71B-9",
                    bool(all_business)
                    and all(e["thread"] != MAIN_IDENT for e in all_business),
                    "主线程存在数据源业务读取")
        stats.check("71B-10",
                    not hasattr(worker_source, "close")
                    and not hasattr(loader_source, "close"),
                    "共享代理意外暴露 close")
        stats.check("71B-11",
                    rec.count("close") == 0
                    and len(close_events_for(rec, shared_sid)) == 0,
                    "发生共享数据源 close")
        stats.check("71B-12",
                    len(ids) == 2 and ids[0] == ids[1]
                    and factory.create_calls == 2,
                    "共享实例被替换或 create 次数异常")
        stats.check("71B-13", loader_logs.count("chats_ready") == 1,
                    "chats_ready=%s" % loader_logs.count("chats_ready"))
        stats.check("71B-14", worker_logs.count("finished_ok") == 1,
                    "finished_ok=%s" % worker_logs.count("finished_ok"))
        stats.check("71B-15",
                    loader_logs.count("finished") == 1
                    and worker_logs.count("finished") == 1,
                    "finished loader=%s worker=%s" % (
                        loader_logs.count("finished"),
                        worker_logs.count("finished")))
        stats.check("71B-16", wait_loader and wait_worker,
                    "QThread.wait(ms) 未全部返回 True")
        stats.check("71B-17",
                    len(ids) == 2 and ids[0] == ids[1]
                    and len(create_set) == 2
                    and all(e["thread"] != MAIN_IDENT for e in all_business),
                    "共享实例被误判为跨线程借用")
        stats.check("71B-18",
                    len(factory.sources) == 2
                    and factory.sources[0] is factory.sources[1],
                    "共享工厂未复用同一个代理对象")
        stats.check("71B-19",
                    len(create_events) == 2
                    and loader_tid is not None
                    and worker_tid is not None
                    and loader_tid != worker_tid
                    and create_set == {loader_tid, worker_tid}
                    and all(e["thread"] in create_set for e in all_business),
                    "create 线程与业务线程未形成一一对应")
        stats.check("71B-20", loader_logs.count("load_failed") == 0,
                    "load_failed=%s" % loader_logs.count("load_failed"))
        stats.check("71B-21", worker_logs.count("failed") == 0,
                    "worker failed=%s" % worker_logs.count("failed"))
        stats.check("71B-22", worker_logs.count("cancelled") == 0,
                    "worker cancelled=%s" % worker_logs.count("cancelled"))
        stats.check("71B-23",
                    len(loader_create_events) == 1
                    and len(diag_events) == 1
                    and diag_tid == loader_tid
                    and loader_create_events[0].get("thread_name")
                    == loader_thread_name
                    and diag_events[0].get("thread_name")
                    == loader_thread_name
                    and loader.objectName() == loader_thread_name,
                    "Loader create/诊断列表线程名称或线程 ID 不对应")
        stats.check("71B-24",
                    len(worker_create_events) == 1
                    and len(plain_events) == 1
                    and bool(worker_get)
                    and plain_tid == worker_tid
                    and worker_create_events[0].get("thread_name")
                    == worker_thread_name
                    and plain_events[0].get("thread_name")
                    == worker_thread_name
                    and all(e.get("thread_name") == worker_thread_name
                            for e in worker_get)
                    and worker.objectName() == worker_thread_name,
                    "Worker create/普通列表/get_messages 线程名称或线程 ID 不对应")
        stats.check("71B-25",
                    len(create_events) == 2
                    and len(loader_create_events) == 1
                    and len(worker_create_events) == 1
                    and loader_tid != worker_tid
                    and create_set == {loader_tid, worker_tid}
                    and loader.objectName() == loader_thread_name
                    and worker.objectName() == worker_thread_name
                    and all(e["thread"] != MAIN_IDENT for e in all_business),
                    "两个 QThread objectName/线程 ID/create 集合不对应")
        stats.check("71B-26",
                    signal_before(loader_logs, "chats_ready", "finished"),
                    "Loader chats_ready 未先于 QThread.finished")
        stats.check("71B-27",
                    signal_before(worker_logs, "finished_ok", "finished"),
                    "Worker finished_ok 未先于 QThread.finished")
    finally:
        barrier.abort()
        loader_cleanup_ok = cleanup_thread(
            loader, stats, "71B-CLEANUP-LOADER")
        worker_cleanup_ok = cleanup_thread(
            worker, stats, "71B-CLEANUP-WORKER")
        if not (loader_cleanup_ok and worker_cleanup_ok):
            retain_fatal_resources(
                "71B", loader=loader, worker=worker,
                factory=factory, barrier=barrier)


# ---------------------------------------------------------------------------
# 测试 71-C：真实 SearchPage 关闭 Loader
# ---------------------------------------------------------------------------
def test_t71_page_close_loader(stats):
    entered = threading.Event()
    release = threading.Event()
    factory = BlockingInstrumentedFactory(
        RAW_TWO, MESSAGES_TWO, "loader", entered, release)
    page = SearchPage(data_source_factory=factory)
    loader = page._loader
    logs = SignalLog()
    if loader is not None:
        loader.chats_ready.connect(
            lambda chats, diagnostics: logs.add(
                "chats_ready", chats=chats, diagnostics=diagnostics))
        loader.load_failed.connect(lambda err: logs.add("load_failed", err=err))
        loader.finished.connect(lambda: logs.add("finished"))

    entered_ok = False
    request_close_value = None
    non_idle = None
    wait_ok = False
    source = None
    try:
        entered_ok = entered.wait(WAIT_EVENT_MS / 1000.0)
        if entered_ok:
            request_close_value = page.request_close()
            non_idle = not page.is_background_idle()
        release.set()
        wait_ok = wait_qthread(loader, label="71C Loader")
        process_events()
        wait_page_idle(page)
        source = factory.sources[0] if factory.sources else None
        loader_tid = factory.create_threads[0] if factory.create_threads else None
        rec = factory.recorder
        loader_sid = source.source_id if source else None
        diag_events = events_for(rec, loader_sid,
                                 {"list_message_chats_with_diagnostics"}) if source else []
        plain_events = events_for(rec, loader_sid, {"list_message_chats"}) if source else []
        close_events = close_events_for(rec, loader_sid) if source else []

        stats.check("71C-1", entered_ok and bool(diag_events),
                    "Loader 未在诊断接口阻塞")
        stats.check("71C-2", len(diag_events) == 1,
                    "diag_events=%r" % diag_events)
        stats.check("71C-3", len(plain_events) == 0,
                    "plain_events=%r" % plain_events)
        stats.check("71C-4", request_close_value is False,
                    "request_close=%r" % request_close_value)
        stats.check("71C-5", non_idle is True,
                    "关闭请求期间页面已 idle")
        stats.check("71C-6",
                    wait_ok and page._loader is None
                    and logs.count("finished") == 1,
                    "Loader 未自然结束/未发 finished")
        stats.check("71C-7", len(close_events) == 1,
                    "close_events=%r" % close_events)
        stats.check("71C-8",
                    len(close_events) == 1 and close_events[0]["thread"] == loader_tid,
                    "close 线程不是 Loader 工作线程")
        stats.check("71C-9", logs.count("chats_ready") == 0,
                    "取消路径误发 chats_ready")
        stats.check("71C-10", logs.count("load_failed") == 0,
                    "取消路径误发 load_failed")
        stats.check("71C-11", page.is_background_idle(),
                    "页面最终非 idle")
        stats.check("71C-12", page._loader is None,
                    "页面 _loader 引用未清理")
        stats.check("71C-13",
                    len(close_events) == 1
                    and close_events[0]["thread"] != MAIN_IDENT,
                    "主线程执行了 close")
        stats.check("71C-14", wait_ok and page._loader is None,
                    "未以 wait 自然结束（不得 terminate）")
        stats.check(
            "71C-15",
            logs.count("chats_ready") == 0
            and logs.count("load_failed") == 0
            and logs.count("finished") == 1,
            "源码 ChatListLoader 取消路径不发业务信号，"
            "无可比较的业务信号先于 QThread.finished",
        )
    finally:
        release.set()
        loader_cleanup_ok = confirm_saved_page_thread(
            loader, page._loader, stats, "71C-SAVED-LOADER", wait_ok)
        page_safe = (
            loader_cleanup_ok
            and page.is_background_idle()
            and page._loader is None
            and page._worker is None
        )
        if page_safe:
            page.deleteLater()
        else:
            if not stats.fatal:
                stats.fatal_check(
                    "71C-CLEANUP-PAGE",
                    "Loader 未安全收口，保留页面引用，禁止 deleteLater",
                )
            retain_fatal_resources(
                "71C", page=page, loader=loader, worker=None,
                factory=factory, release=release)
        process_events()


# ---------------------------------------------------------------------------
# 测试 71-D：真实 SearchPage 关闭 SearchWorker
# ---------------------------------------------------------------------------
def test_t71_page_close_worker(stats):
    entered = threading.Event()
    release = threading.Event()
    factory = BlockingInstrumentedFactory(
        RAW_TWO, MESSAGES_TWO, "worker", entered, release)
    page = SearchPage(data_source_factory=factory)
    logs = SignalLog()
    loader = page._loader
    worker = None
    entered_ok = False
    request_close_value = None
    non_idle = None
    wait_ok = False
    loader_wait_ok = False
    loader_wait_evidence = False
    source = None
    ready_ok = False
    try:
        # 先对保存的 Loader 引用取得直接 wait 证据；页面可能在 READY 前
        # 已 deleteLater 该 QThread，后续用该证据兜底。
        loader_wait_evidence = wait_qthread(
            loader, label="71D Loader pre-READY")
        # P0-3：先确认页面 READY，再进入任何 Worker 操作。
        ready_ok = wait_page_ready(page)
        stats.check("71D-0", ready_ok, "SearchPage 未在超时内进入 READY")
        if not ready_ok:
            return

        # READY 后再次直接核验保存的 Loader；未确认自然结束不启动 Worker。
        loader_wait_ok = wait_qthread(loader, label="71D Loader")
        if not loader_wait_ok and page._loader is None and loader_wait_evidence:
            loader_wait_ok = True
        stats.check(
            "71D-0A",
            loader_wait_ok,
            "Loader QThread.wait(ms) 未返回 True",
        )
        if not loader_wait_ok:
            return

        wide_dates(page)
        page.chat_combo.setCurrentIndex(0)
        stats.check("71D-1", page.chat_combo.currentData() is None,
                    "下拉当前不是全部会话")
        page.kw_edit.setText("hit")
        page._start()
        worker = page._worker
        if worker is None:
            stats.check("71D-2A", False, "SearchPage 未创建 Worker")
            return
        worker.finished_ok.connect(
            lambda result: logs.add("finished_ok", result=result))
        worker.failed.connect(lambda err: logs.add("failed", err=err))
        worker.cancelled.connect(lambda: logs.add("cancelled"))
        worker.finished.connect(lambda: logs.add("finished"))

        # P0-3：必须等待 Worker 真实进入阻塞 get_messages，再读取快照。
        entered_ok = entered.wait(WAIT_EVENT_MS / 1000.0)
        stats.check("71D-8", entered_ok,
                    "Worker 未进入 get_messages 阻塞")
        if not entered_ok:
            return

        # 以下所有 Worker 相关记录均在 entered 之后读取，避免不完整快照。
        stats.check("71D-2", worker.chats is None,
                    "SearchPage 未传入 chats=None")
        stats.check("71D-3",
                    factory.create_calls == 2 and len(factory.sources) == 2,
                    "Worker create 次数/来源异常")
        if len(factory.sources) > 1:
            source = factory.sources[1]
        rec = factory.recorder
        worker_sid = source.source_id if source else None
        worker_create_events = (
            create_events_for(rec, worker_sid) if worker_sid is not None else [])
        # P0-2：Worker create 线程只从 create 事件读取。
        worker_tid = (worker_create_events[0]["thread"]
                      if len(worker_create_events) == 1 else None)
        stats.check("71D-4",
                    len(worker_create_events) == 1
                    and worker_tid is not None
                    and worker_tid != MAIN_IDENT,
                    "Worker create 不在工作线程或 create 次数异常")
        attr_plain = attr_events_for(rec, worker_sid, "list_message_chats") if source else []
        attr_get = attr_events_for(rec, worker_sid, "get_messages") if source else []
        stats.check("71D-5",
                    bool(attr_plain) and bool(attr_get)
                    and all(e["thread"] == worker_tid for e in attr_plain)
                    and all(e["thread"] == worker_tid for e in attr_get),
                    "接口有效性属性访问不在 Worker 工作线程")
        plain_events = events_for(rec, worker_sid, {"list_message_chats"}) if source else []
        get_events = events_for(rec, worker_sid, {"get_messages"}) if source else []
        stats.check("71D-6",
                    len(plain_events) == 1 and plain_events[0]["thread"] == worker_tid,
                    "plain_events=%r" % plain_events)
        stats.check("71D-7",
                    len(get_events) == 1 and get_events[0]["thread"] == worker_tid,
                    "get_events=%r" % get_events)

        request_close_value = page.request_close()
        non_idle = not page.is_background_idle()
        release.set()
        wait_ok = wait_qthread(worker, label="71D Worker")
        process_events()
        wait_page_idle(page)
        # close 发生在释放阻塞之后，必须在收口后重新取快照。
        close_events = close_events_for(rec, worker_sid) if source else []
        stats.check("71D-9", request_close_value is False,
                    "request_close=%r" % request_close_value)
        stats.check("71D-10", non_idle is True,
                    "关闭请求期间页面已 idle")
        stats.check("71D-11",
                    worker is not None
                    and logs.count("cancelled") == 1,
                    "cancelled=%s" % logs.count("cancelled"))
        stats.check("71D-12", logs.count("finished_ok") == 0,
                    "finished_ok=%s" % logs.count("finished_ok"))
        stats.check("71D-13", len(close_events) == 1,
                    "close_events=%r" % close_events)
        stats.check("71D-14",
                    len(close_events) == 1 and close_events[0]["thread"] == worker_tid,
                    "close 线程不是 Worker 工作线程")
        stats.check("71D-15", page.is_background_idle(),
                    "页面最终非 idle")
        stats.check("71D-16", page._worker is None,
                    "页面 _worker 引用未清理")
        stats.check("71D-17",
                    len(close_events) == 1
                    and close_events[0]["thread"] != MAIN_IDENT,
                    "主线程执行了 close")
        stats.check("71D-18",
                    wait_ok and page._worker is None,
                    "未以 wait 自然结束（不得 terminate）")
        stats.check("71D-19", logs.count("finished") == 1,
                    "QThread.finished=%s" % logs.count("finished"))
        stats.check("71D-20", logs.count("failed") == 0,
                    "worker failed=%s" % logs.count("failed"))
        stats.check("71D-21",
                    signal_before(logs, "cancelled", "finished"),
                    "Worker cancelled 未先于 QThread.finished")
    finally:
        release.set()
        loader_cleanup_ok = confirm_saved_page_thread(
            loader, page._loader, stats, "71D-SAVED-LOADER", loader_wait_ok)
        worker_cleanup_ok = confirm_saved_page_thread(
            worker, page._worker, stats, "71D-SAVED-WORKER", wait_ok)
        page_safe = (
            worker_cleanup_ok
            and loader_cleanup_ok
            and page.is_background_idle()
            and page._worker is None
            and page._loader is None
        )
        if page_safe:
            page.deleteLater()
        else:
            if not stats.fatal:
                stats.fatal_check(
                    "71D-CLEANUP-PAGE",
                    "Worker/Loader 未安全收口，保留页面引用，禁止 deleteLater",
                )
            retain_fatal_resources(
                "71D", page=page, loader=loader, worker=worker,
                factory=factory, release=release)
        process_events()


# ---------------------------------------------------------------------------
# 独立运行入口
# ---------------------------------------------------------------------------
def main():
    results = []
    cases = [
        ("test_t69_data_scope", test_t69_data_scope),
        ("test_t71_isolated_success", test_t71_isolated_success),
        ("test_t71_shared_success", test_t71_shared_success),
        ("test_t71_page_close_loader", test_t71_page_close_loader),
        ("test_t71_page_close_worker", test_t71_page_close_worker),
    ]
    for name, fn in cases:
        stats = run_case(name, fn, results)
        if stats.fatal:
            print(
                "\nABORT: %s 未安全收口，停止后续用例，等待架构负责人审查" % name)
            break

    total_passed = sum(item.passed for item in results)
    total_failed = sum(item.failed for item in results)
    print("\n===== E5 fake integration summary =====")
    for item in results:
        print("%s: %d passed, %d failed%s" % (
            item.name, item.passed, item.failed,
            "  [FATAL: 线程未收口]" if item.fatal else ""))
    print("TOTAL: %d passed, %d failed" % (total_passed, total_failed))
    if FATAL_KEEPALIVE:
        print("\nFATAL RESOURCE KEEPALIVE:")
        for item in FATAL_KEEPALIVE:
            print(
                "  %s page=%r loader=%r worker=%r factory=%r "
                "release=%r barrier=%r thread=%r"
                % (item.get("label"), item.get("page"), item.get("loader"),
                   item.get("worker"), item.get("factory"), item.get("release"),
                   item.get("barrier"), item.get("thread")))
    return 0 if total_failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
