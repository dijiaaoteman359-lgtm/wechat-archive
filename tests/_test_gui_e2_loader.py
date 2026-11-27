# -*- coding: utf-8 -*-
"""E2 测试：ChatListLoader 异步会话列表加载、SearchPage 工厂注入与最低关闭保护。

真实 QApplication + 真实 QThread.start()；不 mock start。
覆盖基线测试 11—35、74、75、78—82、85、87 及 90 的 Loader/诊断场景（②④）。
E2 验收前修正：资源生命周期、线程归属、信号/关闭顺序、协作取消、close 哨兵变体。
"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"
import sys
import time
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

from gui.data_source import (
    ChatListDiagnostics,
    FakeIsolatedDataSourceFactory,
)
from gui.workers.chat_list_loader import ChatListLoader
from gui.pages.search_page import (
    SearchPage, CONFIG_ERROR, LOADING_CHATS, READY, READY_WITH_ANOMALIES,
    EMPTY_CHATS, LOAD_FAILED,
)
from gui.main_window import MainWindow

app = QApplication.instance() or QApplication([])
MAIN_IDENT = threading.get_ident()

PASSED = 0
FAILED = 0


def check(name, cond):
    global PASSED, FAILED
    if cond:
        print("  OK  %s" % name)
        PASSED += 1
    else:
        print("  FAIL %s" % name)
        FAILED += 1


# ---------- 测试替身 ----------
class PlainDS:
    """普通数据源（无诊断接口）。"""

    def __init__(self, chats, record=None):
        self._chats = chats
        self.record = record
        self.list_calls = 0
        self.list_ident = None

    def list_message_chats(self):
        self.list_calls += 1
        self.list_ident = threading.get_ident()
        return [dict(c) if isinstance(c, dict) else c for c in self._chats]

    def get_messages(self, user, limit=20, offset=0):
        return []


class DiagDS:
    """可配置诊断数据源。"""

    def __init__(self, chats, diag=None, raise_diag=False, bad_struct=False,
                 diag_attr_raises=False, plain_attr_raises=False,
                 no_get_messages=False, record=None):
        self._chats = chats
        self._diag = diag or ChatListDiagnostics()
        self._raise_diag = raise_diag
        self._bad_struct = bad_struct
        self._diag_attr_raises = diag_attr_raises
        self._plain_attr_raises = plain_attr_raises
        self._no_get_messages = no_get_messages
        self.record = record
        self.diag_calls = 0
        self.plain_calls = 0

    def list_message_chats(self):
        if self._plain_attr_raises:
            raise RuntimeError("plain 属性访问模拟异常")
        self.plain_calls += 1
        return [dict(c) if isinstance(c, dict) else c for c in self._chats]

    def list_message_chats_with_diagnostics(self):
        self.diag_calls += 1
        if self._raise_diag:
            raise RuntimeError("诊断接口调用异常")
        if self._bad_struct:
            return ("not-a-tuple",)
        return [dict(c) if isinstance(c, dict) else c for c in self._chats], self._diag

    def get_messages(self, user, limit=20, offset=0):
        return []


class StubFactory:
    def __init__(self, ds=None, make=None):
        self._ds = ds
        self._make = make
        self.create_calls = 0
        self.create_ident = None

    def create(self):
        self.create_calls += 1
        self.create_ident = threading.get_ident()
        return self._make() if self._make else self._ds


# ---------- E2 修正：生命周期记录型替身 ----------
class RecDS:
    """记录 create/read/close 次数、线程 ident 与执行顺序的数据源。"""

    def __init__(self, chats, events, use_diag=False):
        self._chats = chats
        self.events = events
        self._use_diag = use_diag
        self.close_calls = 0
        self.close_ident = None
        self.list_ident = None
        self.diag_ident = None

    def list_message_chats(self):
        self.list_ident = threading.get_ident()
        self.events.append("read")
        return [dict(c) if isinstance(c, dict) else c for c in self._chats]

    def list_message_chats_with_diagnostics(self):
        self.diag_ident = threading.get_ident()
        self.events.append("read")
        return [dict(c) if isinstance(c, dict) else c for c in self._chats], ChatListDiagnostics()

    def get_messages(self, user, limit=20, offset=0):
        return []

    def close(self):
        self.close_calls += 1
        self.close_ident = threading.get_ident()
        self.events.append("close")


class RecFactory:
    def __init__(self, ds):
        self._ds = ds
        self.create_calls = 0
        self.create_ident = None
        self.events = ds.events

    def create(self):
        self.create_calls += 1
        self.create_ident = threading.get_ident()
        self.events.append("create")
        return self._ds


def run_loader(factory, timeout=5):
    """真实启动 Loader 并等待其自然结束，返回结果字典。"""
    res = {"chats": None, "diag": None, "failed": None}
    loader = ChatListLoader(factory)
    loader.chats_ready.connect(lambda c, d: res.update(chats=c, diag=d))
    loader.load_failed.connect(lambda e: res.update(failed=e))
    loader.start()
    finished = loader.wait(timeout * 1000)
    app.processEvents()
    res["loader"] = loader
    res["wait_ok"] = finished
    if not finished:
        print("  WARN run_loader 等待超时（%ds）" % timeout)
    return res


def run_loader_recorded(factory, events, timeout=5):
    """真实启动 Loader，记录业务信号事件顺序，返回结果字典。"""
    res = {"chats": None, "diag": None, "failed": None, "logs": []}
    loader = ChatListLoader(factory)
    loader.chats_ready.connect(
        lambda c, d: (res.update(chats=c, diag=d), events.append("chats_ready"))
    )
    loader.load_failed.connect(
        lambda e: (res.update(failed=e), events.append("load_failed"))
    )
    loader.log.connect(lambda m: res["logs"].append(m))
    loader.start()
    finished = loader.wait(timeout * 1000)
    app.processEvents()
    res["loader"] = loader
    res["wait_ok"] = finished
    if not finished:
        print("  WARN run_loader_recorded 等待超时（%ds）" % timeout)
    return res


def wait_page_loader(page, timeout=5):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if page._loader is None:
            return True
        time.sleep(0.02)
    app.processEvents()
    if page._loader is not None:
        print("  WARN wait_page_loader 等待超时（%ds）" % timeout)
    return page._loader is None


def usernames(chats):
    return [c["username"] for c in chats]


# ---------- 9.3 Loader 诊断接口优先级与统计合并 ----------
def test_loader_priority():
    print("\n[9.3] 诊断接口优先级与统计合并")

    # 11 诊断数据源优先调用诊断接口
    ds = DiagDS([{"username": "u1", "name": "甲", "message_count": 1}])
    res = run_loader(StubFactory(ds))
    check("11 诊断接口被优先调用", res["failed"] is None and ds.diag_calls == 1 and ds.plain_calls == 0)
    check("11 返回有效会话", usernames(res["chats"]) == ["u1"])

    # 12 普通数据源回退普通接口，适配器统计为 0
    plain = PlainDS([{"username": "p1", "name": "乙", "message_count": 2}])
    res = run_loader(StubFactory(plain))
    check("12 无诊断回退普通接口", res["failed"] is None and plain.list_calls == 1)
    check("12 适配器统计为 0", res["diag"]["adapter"].total == 0)

    # 13 适配器与 Loader 统计分别保留并相加
    adapter_diag = ChatListDiagnostics(invalid_username=1)
    mixed = [
        {"username": "a", "name": "A", "message_count": 1},
        {"username": "", "name": "脏", "message_count": 1},  # Loader 侧再计 invalid_username
    ]
    ds = DiagDS(mixed, diag=adapter_diag)
    res = run_loader(StubFactory(ds))
    check("13 加载成功", res["failed"] is None)
    check("13 适配器统计保留", res["diag"]["adapter"].invalid_username == 1)
    check("13 Loader 统计保留", res["diag"]["loader"].invalid_username == 1)
    check("13 合计正确", res["diag"]["total_anomalies"] == 2)

    # 14 适配器已过滤记录不再被 Loader 重复计数
    clean = [{"username": "k1", "name": "K", "message_count": 0}]
    ds = DiagDS(clean, diag=ChatListDiagnostics(invalid_records=2, invalid_username=3))
    res = run_loader(StubFactory(ds))
    check("14 Loader 不重复计数", res["failed"] is None and res["diag"]["loader"].total == 0)
    check("14 适配器异常保留", res["diag"]["adapter"].total == 5)

    # 15 诊断接口抛异常 → 整体失败，不回退普通接口
    ds = DiagDS([{"username": "x"}], raise_diag=True)
    res = run_loader(StubFactory(ds))
    check("15 诊断异常整体失败", res["failed"] is not None and res["chats"] is None)
    check("15 未回退普通接口", ds.plain_calls == 0)

    # 16 诊断返回结构错误 → 整体失败
    ds = DiagDS([{"username": "x"}], bad_struct=True)
    res = run_loader(StubFactory(ds))
    check("16 非二元组整体失败", res["failed"] is not None)

    # 17 有效 username 集合规范化一致
    plain = PlainDS([{"username": "  u7 ", "name": "七", "message_count": 1}])
    res = run_loader(StubFactory(plain))
    check("17 有效 username 规范化", usernames(res["chats"]) == ["u7"])

    # 18 普通接口兼容：search.py 不感知诊断接口（结构性，未修改 search.py）
    check("18 普通接口返回 list", isinstance(res["chats"], list))


def test_loader_validation():
    print("\n[9.4] 会话列表加载与校验")

    # 21 返回非列表 → 整体失败
    class BadList:
        def list_message_chats(self):
            return {"not": "list"}

        def get_messages(self, *a, **k):
            return []

    res = run_loader(StubFactory(BadList()))
    check("21 非列表整体失败", res["failed"] is not None)

    # 22 非字典元素跳过并计数
    plain = PlainDS([None, "x", {"username": "r1", "name": "R", "message_count": 1}])
    res = run_loader(StubFactory(plain))
    check("22 脏元素剔除", usernames(res["chats"]) == ["r1"])
    check("22 计 invalid_records", res["diag"]["loader"].invalid_records == 2)

    # 23 缺 username
    plain = PlainDS([{"name": "无标识", "message_count": 1}])
    res = run_loader(StubFactory(plain))
    check("23 缺 username 剔除", res["chats"] == [])
    check("23 计 invalid_username", res["diag"]["loader"].invalid_username == 1)

    # 24 非字符串 username
    plain = PlainDS([{"username": 123, "name": "N", "message_count": 1}])
    res = run_loader(StubFactory(plain))
    check("24 非字符串 username 剔除", res["chats"] == [])
    check("24 计 invalid_username", res["diag"]["loader"].invalid_username == 1)

    # 25 空/纯空白 username
    plain = PlainDS([{"username": "   ", "name": "B", "message_count": 1}])
    res = run_loader(StubFactory(plain))
    check("25 空白 username 剔除", res["chats"] == [])
    check("25 计 invalid_username", res["diag"]["loader"].invalid_username == 1)

    # 26 首尾空白规范化
    plain = PlainDS([{"username": "  u26  ", "name": "二六", "message_count": 1}])
    res = run_loader(StubFactory(plain))
    check("26 空白被 strip", usernames(res["chats"]) == ["u26"])

    # 27 重复只保留第一条
    plain = PlainDS([
        {"username": "dup", "name": "首条", "message_count": 1},
        {"username": "dup", "name": "次条", "message_count": 2},
    ])
    res = run_loader(StubFactory(plain))
    check("27 重复只留首条", len(res["chats"]) == 1 and res["chats"][0]["name"] == "首条")
    check("27 计 duplicate_username", res["diag"]["loader"].duplicate_username == 1)

    # 28 name 纯空白回退 username
    plain = PlainDS([{"username": "u28", "name": "   ", "message_count": 1}])
    res = run_loader(StubFactory(plain))
    check("28 空白 name 回退 username", res["chats"][0]["name"] == "u28")

    # 29 name 非字符串回退并计数
    plain = PlainDS([{"username": "u29", "name": 99, "message_count": 1}])
    res = run_loader(StubFactory(plain))
    check("29 非字符串 name 回退 username", res["chats"][0]["name"] == "u29")
    check("29 计 invalid_name", res["diag"]["loader"].invalid_name == 1)

    # 30 message_count 缺失补 0
    plain = PlainDS([{"username": "u30", "name": "三零"}])
    res = run_loader(StubFactory(plain))
    check("30 缺失补 0", res["chats"][0]["message_count"] == 0)
    check("30 不计异常", res["diag"]["loader"].invalid_message_count == 0)

    # 31 message_count 非法类型规整 0 并计数
    plain = PlainDS([{"username": "u31", "name": "三一", "message_count": "abc"}])
    res = run_loader(StubFactory(plain))
    check("31 非法类型规整 0", res["chats"][0]["message_count"] == 0)
    check("31 计 invalid_message_count", res["diag"]["loader"].invalid_message_count == 1)

    # 32 负数规整 0 并计数
    plain = PlainDS([{"username": "u32", "name": "三二", "message_count": -5}])
    res = run_loader(StubFactory(plain))
    check("32 负数规整 0", res["chats"][0]["message_count"] == 0)
    check("32 计 invalid_message_count", res["diag"]["loader"].invalid_message_count == 1)

    # 33 bool 识别为非法
    plain = PlainDS([{"username": "u33", "name": "三三", "message_count": True}])
    res = run_loader(StubFactory(plain))
    check("33 bool 规整 0", res["chats"][0]["message_count"] == 0)
    check("33 计 invalid_message_count", res["diag"]["loader"].invalid_message_count == 1)


def test_loader_instance_and_diag_checks():
    print("\n[9.7] Loader 实例与诊断属性检查")

    # 74 create() 返回 None → 整体失败
    res = run_loader(StubFactory(make=lambda: None))
    check("74 None 数据源整体失败", res["failed"] is not None)

    # 75 缺少可调用 list_message_chats → 整体失败
    class NoList:
        def get_messages(self, *a, **k):
            return []

    res = run_loader(StubFactory(NoList()))
    check("75 缺 list_message_chats 整体失败", res["failed"] is not None)

    # 78 无诊断属性 → 普通接口，适配器统计 0
    plain = PlainDS([{"username": "v1", "name": "V", "message_count": 1}])
    res = run_loader(StubFactory(plain))
    check("78 缺诊断属性走普通接口", res["failed"] is None and res["diag"]["adapter"].total == 0)

    # 79 诊断属性存在但不可调用 → 整体失败，不降级
    class NonCallableDiag:
        def list_message_chats(self):
            return [{"username": "v2", "name": "V2", "message_count": 1}]

        def get_messages(self, *a, **k):
            return []

        list_message_chats_with_diagnostics = 123

    res = run_loader(StubFactory(NonCallableDiag()))
    check("79 不可调用诊断整体失败", res["failed"] is not None)

    # 80 诊断可调用 → 优先
    ds = DiagDS([{"username": "v3", "name": "V3", "message_count": 1}])
    res = run_loader(StubFactory(ds))
    check("80 可调用诊断被优先", res["failed"] is None and ds.diag_calls == 1)

    # 81 诊断调用异常 → 整体失败，不回退
    ds = DiagDS([{"username": "v4"}], raise_diag=True)
    res = run_loader(StubFactory(ds))
    check("81 诊断调用异常整体失败", res["failed"] is not None and ds.plain_calls == 0)

    # 82 诊断统计字段非法（负数 / bool / 错误类型）→ 整体失败
    bad_diag = ChatListDiagnostics(invalid_username=-1)
    ds = DiagDS([{"username": "v5"}], diag=bad_diag)
    res = run_loader(StubFactory(ds))
    check("82 负数统计整体失败", res["failed"] is not None)

    # 82 补充：bool 统计值同样判定为非法
    bool_diag = ChatListDiagnostics(invalid_username=True)
    ds = DiagDS([{"username": "v5b"}], diag=bool_diag)
    res = run_loader(StubFactory(ds))
    check("82 bool 统计整体失败", res["failed"] is not None)

    class BadTypeDiag:
        def list_message_chats(self):
            return [{"username": "v6", "name": "V6", "message_count": 1}]

        def get_messages(self, *a, **k):
            return []

        def list_message_chats_with_diagnostics(self):
            return self.list_message_chats(), "not-a-diagnostics"

    res = run_loader(StubFactory(BadTypeDiag()))
    check("82 统计类型错误整体失败", res["failed"] is not None)

    # 90② 基础 list_message_chats 属性访问本身抛异常 → 整体失败
    class PropRaisePlain:
        def get_messages(self, *a, **k):
            return []

        @property
        def list_message_chats(self):
            raise RuntimeError("属性访问异常")

    res = run_loader(StubFactory(PropRaisePlain()))
    check("90② 基础接口属性访问异常整体失败", res["failed"] is not None)

    # 90④ 诊断接口属性访问本身抛异常 → 整体失败，不回退
    class PropRaiseDiag:
        def list_message_chats(self):
            return [{"username": "v8", "name": "V8", "message_count": 1}]

        def get_messages(self, *a, **k):
            return []

        @property
        def list_message_chats_with_diagnostics(self):
            raise RuntimeError("诊断属性访问异常")

    res = run_loader(StubFactory(PropRaiseDiag()))
    check("90④ 诊断属性访问异常整体失败", res["failed"] is not None)


# ---------- E2 修正：资源生命周期、线程归属与信号/关闭顺序 ----------
def test_lifecycle_success():
    print("\n[E2修正] 正常成功路径：create/read/close 线程归属与顺序")

    events = []
    ds = RecDS([{"username": "l1", "name": "生命周期", "message_count": 3}], events)
    factory = RecFactory(ds)
    res = run_loader_recorded(factory, events)

    check("生命周期 等待自然结束", res["wait_ok"])
    check("生命周期 create 恰好一次", factory.create_calls == 1)
    check("生命周期 read 已执行", (ds.list_ident or ds.diag_ident) is not None)
    check("生命周期 close 恰好一次", ds.close_calls == 1)
    check("生命周期 create/read/close 同属工作线程",
          factory.create_ident is not None
          and factory.create_ident == (ds.list_ident or ds.diag_ident)
          and ds.close_ident == factory.create_ident)
    check("生命周期工作线程 != GUI 主线程",
          factory.create_ident != MAIN_IDENT and ds.close_ident != MAIN_IDENT)
    check("生命周期 顺序 create→read→close→chats_ready",
          events == ["create", "read", "close", "chats_ready"])
    check("生命周期 发出 chats_ready", res["chats"] is not None and res["failed"] is None)
    check("生命周期 未发 load_failed", res["failed"] is None)


def test_lifecycle_failure_closes():
    print("\n[E2修正] 创建后加载失败：已创建数据源必须 close 一次，close 先于 load_failed")

    def make_case(name, ds_factory):
        events = []
        ds = ds_factory(events)
        factory = RecFactory(ds)
        res = run_loader_recorded(factory, events)
        print("\n  -- 场景：%s" % name)
        check(name + " 等待自然结束", res["wait_ok"])
        check(name + " create 已成功返回数据源", factory.create_calls == 1)
        check(name + " 发出 load_failed", res["failed"] is not None)
        check(name + " close 恰好一次", ds.close_calls == 1)
        check(name + " close 在工作线程", ds.close_ident is not None and ds.close_ident != MAIN_IDENT)
        check(name + " close 先于 load_failed", events[-1] == "load_failed" and "close" in events)
        check(name + " 未发 chats_ready", res["chats"] is None)

    class NoGetMessagesRec:
        def __init__(self, events):
            self.events = events
            self.close_calls = 0
            self.close_ident = None

        def list_message_chats(self):
            return [{"username": "n1", "name": "N", "message_count": 1}]

        def close(self):
            self.close_calls += 1
            self.close_ident = threading.get_ident()
            self.events.append("close")

    def no_get_messages(events):
        return NoGetMessagesRec(events)

    class PropRaiseListRec:
        def __init__(self, events):
            self.events = events
            self.close_calls = 0
            self.close_ident = None

        def get_messages(self, *a, **k):
            return []

        @property
        def list_message_chats(self):
            raise RuntimeError("基础列表属性访问异常")

        def close(self):
            self.close_calls += 1
            self.close_ident = threading.get_ident()
            self.events.append("close")

    def prop_raise_list(events):
        return PropRaiseListRec(events)

    class DiagRaiseRec:
        def __init__(self, events):
            self.events = events
            self.close_calls = 0
            self.close_ident = None

        def list_message_chats(self):
            return []

        def list_message_chats_with_diagnostics(self):
            raise RuntimeError("诊断接口调用异常")

        def get_messages(self, *a, **k):
            return []

        def close(self):
            self.close_calls += 1
            self.close_ident = threading.get_ident()
            self.events.append("close")

    def diag_raise(events):
        return DiagRaiseRec(events)

    class BadStructRec:
        def __init__(self, events):
            self.events = events
            self.close_calls = 0
            self.close_ident = None

        def list_message_chats(self):
            return []

        def list_message_chats_with_diagnostics(self):
            return ("not-a-tuple",)

        def get_messages(self, *a, **k):
            return []

        def close(self):
            self.close_calls += 1
            self.close_ident = threading.get_ident()
            self.events.append("close")

    def bad_struct(events):
        return BadStructRec(events)

    class PlainRaiseRec:
        def __init__(self, events):
            self.events = events
            self.close_calls = 0
            self.close_ident = None

        def list_message_chats(self):
            raise RuntimeError("普通列表接口调用异常")

        def get_messages(self, *a, **k):
            return []

        def close(self):
            self.close_calls += 1
            self.close_ident = threading.get_ident()
            self.events.append("close")

    def plain_raise(events):
        return PlainRaiseRec(events)

    make_case("缺 get_messages", no_get_messages)
    make_case("基础接口属性访问异常", prop_raise_list)
    make_case("诊断接口调用异常", diag_raise)
    make_case("诊断结构错误", bad_struct)
    make_case("普通接口调用异常", plain_raise)

    # create() 抛异常 / 返回 None：不存在可关闭实例，不调 close
    class RaiseCreateFactory:
        def __init__(self):
            self.create_calls = 0

        def create(self):
            self.create_calls += 1
            raise RuntimeError("工厂创建异常")

    f = RaiseCreateFactory()
    res = run_loader(f)
    check("create 抛异常整体失败", res["failed"] is not None)
    check("create 抛异常不调 close（无实例）", f.create_calls == 1)

    none_factory = StubFactory(make=lambda: None)
    res = run_loader(none_factory)
    check("create 返回 None 整体失败", res["failed"] is not None)


def test_close_variants():
    print("\n[E2修正] close 属性哨兵变体：缺失 / None / 123 / 属性访问异常 / close 抛异常")

    def run_with_close(close_mode):
        events = []
        chat = [{"username": "c1", "name": "C", "message_count": 1}]

        if close_mode == "absent":
            class NoCloseDS:
                def __init__(self):
                    self.events = events
                    self.close_calls = 0
                    self.close_ident = None

                def list_message_chats(self):
                    events.append("read")
                    return [dict(c) for c in chat]

                def list_message_chats_with_diagnostics(self):
                    events.append("read")
                    return [dict(c) for c in chat], ChatListDiagnostics()

                def get_messages(self, *a, **k):
                    return []

            ds = NoCloseDS()
        else:
            class VariantDS(RecDS):
                def __init__(self):
                    super().__init__(chat, events)

            ds = VariantDS()
            if close_mode == "none":
                ds.close = None
            elif close_mode == "number":
                ds.close = 123
            elif close_mode == "raise":
                def _close(self):
                    raise RuntimeError("close() 抛异常")
                VariantDS.close = _close
            elif close_mode == "attr_raise":
                VariantDS.close = property(
                    lambda s: (_ for _ in ()).throw(RuntimeError("close 属性访问异常"))
                )

        res = run_loader_recorded(RecFactory(ds), events)
        return res, ds, events

    # 无 close 属性：正常释放，无清理异常
    res, ds, events = run_with_close("absent")
    check("absent 无 close 仍成功", res["failed"] is None and res["chats"] is not None)
    check("absent 未记清理异常", res["logs"] == [] and ds.close_calls == 0)

    # close=None：记录清理契约异常，仍发 chats_ready
    res, ds, events = run_with_close("none")
    check("close=None 仍发 chats_ready", res["failed"] is None and res["chats"] is not None)
    check("close=None 记录契约异常", any("不可调用" in m for m in res["logs"]))

    # close=123：记录清理契约异常，仍发 chats_ready
    res, ds, events = run_with_close("number")
    check("close=123 仍发 chats_ready", res["failed"] is None and res["chats"] is not None)
    check("close=123 记录契约异常", any("不可调用" in m for m in res["logs"]))

    # close 属性访问异常：记录清理异常，仍发 chats_ready
    res, ds, events = run_with_close("attr_raise")
    check("close 属性异常仍发 chats_ready", res["failed"] is None and res["chats"] is not None)
    check("close 属性异常记录清理异常", len(res["logs"]) >= 1)

    # close() 抛异常：记录清理异常，仍发 chats_ready
    res, ds, events = run_with_close("raise")
    check("close() 抛异常仍发 chats_ready", res["failed"] is None and res["chats"] is not None)
    check("close() 抛异常记录清理异常", len(res["logs"]) >= 1)

    # 业务失败 + close 失败：保留原始业务异常，close 异常不覆盖
    events = []

    class FailAndCloseRaise:
        def __init__(self):
            self.events = events
            self.close_calls = 0

        def list_message_chats(self):
            raise RuntimeError("原始业务异常")

        def get_messages(self, *a, **k):
            return []

        def close(self):
            self.close_calls += 1
            raise RuntimeError("close 异常")

    ds = FailAndCloseRaise()
    res = run_loader_recorded(RecFactory(ds), events)
    check("失败+close失败 仍发 load_failed", res["failed"] is not None)
    check("失败+close失败 保留原始业务异常", "原始业务异常" in res["failed"])
    check("失败+close失败 未被 close 异常覆盖", "close 异常" not in res["failed"])
    check("失败+close失败 close 已尝试一次", ds.close_calls == 1)
    check("失败+close失败 记录清理异常", len(res["logs"]) >= 1)


def test_cancel_before_start():
    print("\n[E2修正] 协作取消：start 前取消")
    events = []
    ds = RecDS([{"username": "b1", "name": "B", "message_count": 1}], events)
    factory = RecFactory(ds)
    loader = ChatListLoader(factory)
    loader.chats_ready.connect(lambda c, d: events.append("chats_ready"))
    loader.load_failed.connect(lambda e: events.append("load_failed"))
    loader.cancel()
    loader.start()
    finished = loader.wait(5000)
    app.processEvents()
    check("启动前取消 线程自然结束", finished and loader.isFinished())
    check("启动前取消 create 未被调用", factory.create_calls == 0)
    check("启动前取消 未发 chats_ready", "chats_ready" not in events)
    check("启动前取消 未发 load_failed", "load_failed" not in events)


def test_cancel_during_create():
    print("\n[E2修正] 协作取消：create 阻塞期间取消")
    gate = threading.Event()
    entered = threading.Event()
    events = []

    class BlockingFactory:
        def __init__(self):
            self.create_calls = 0
            self.ds = None

        def create(self):
            self.create_calls += 1
            entered.set()
            events.append("create")
            gate.wait(3)
            self.ds = RecDS([{"username": "c1", "name": "C", "message_count": 1}], events)
            return self.ds

    factory = BlockingFactory()
    loader = ChatListLoader(factory)
    loader.chats_ready.connect(lambda c, d: events.append("chats_ready"))
    loader.load_failed.connect(lambda e: events.append("load_failed"))
    loader.start()

    check("等待进入 create", entered.wait(3000))
    loader.cancel()
    gate.set()

    finished = loader.wait(5000)
    app.processEvents()
    ds = factory.ds
    check("create 阻塞取消 线程自然结束", finished and loader.isFinished())
    check("create 阻塞取消 create 恰好一次", factory.create_calls == 1)
    check("create 阻塞取消 数据源已创建", ds is not None)
    if ds is not None:
        check("create 阻塞取消 close 恰好一次", ds.close_calls == 1)
        check("create 阻塞取消 close 在工作线程", ds.close_ident is not None and ds.close_ident != MAIN_IDENT)
    check("create 阻塞取消 后续接口未调用", ds is None or ds.list_ident is None)
    check("create 阻塞取消 未发 chats_ready", "chats_ready" not in events)
    check("create 阻塞取消 未发 load_failed", "load_failed" not in events)


def test_cancel_during_list():
    print("\n[E2修正] 协作取消：list_message_chats 阻塞期间取消")
    gate = threading.Event()
    entered = threading.Event()
    events = []

    class BlockingListDS:
        def __init__(self):
            self.close_calls = 0
            self.close_ident = None
            self.list_entered = entered

        def list_message_chats(self):
            self.list_entered.set()
            events.append("read")
            gate.wait(3)
            return [{"username": "d1", "name": "D", "message_count": 1}]

        def get_messages(self, *a, **k):
            return []

        def close(self):
            self.close_calls += 1
            self.close_ident = threading.get_ident()
            events.append("close")

    ds = BlockingListDS()

    class Factory:
        def __init__(self):
            self.create_calls = 0

        def create(self):
            self.create_calls += 1
            events.append("create")
            return ds

    factory = Factory()
    loader = ChatListLoader(factory)
    loader.chats_ready.connect(lambda c, d: events.append("chats_ready"))
    loader.load_failed.connect(lambda e: events.append("load_failed"))
    loader.start()

    check("等待进入 list_message_chats", entered.wait(3000))
    loader.cancel()
    gate.set()

    finished = loader.wait(5000)
    app.processEvents()
    check("列表阻塞取消 线程自然结束", finished and loader.isFinished())
    check("列表阻塞取消 close 恰好一次", ds.close_calls == 1)
    check("列表阻塞取消 close 在工作线程", ds.close_ident is not None and ds.close_ident != MAIN_IDENT)
    check("列表阻塞取消 未发 chats_ready", "chats_ready" not in events)
    check("列表阻塞取消 未发 load_failed", "load_failed" not in events)


def test_page_config_and_async():
    print("\n[9.4/9.4.1] 页面工厂注入与异步加载")

    # 19 构造期间不调用数据源列表接口
    plain = PlainDS([{"username": "w1", "name": "W", "message_count": 1}])
    factory = StubFactory(plain)
    page = SearchPage(data_source_factory=factory)
    try:
        check("19 构造期未同步查询", plain.list_calls == 0)
        wait_page_loader(page)
        check("19 列表在后台加载完成", page._state in (READY, READY_WITH_ANOMALIES))
        check("19 create 在后台线程", factory.create_ident != MAIN_IDENT)
        check("19 列表读取在后台线程", plain.list_ident != MAIN_IDENT)
    finally:
        page.request_close()
        wait_page_loader(page)
        page.deleteLater()
        app.processEvents()

    # 工厂为空 → CONFIG_ERROR，不启动 Loader、不查询
    page = SearchPage(data_source_factory=None)
    try:
        check("None 工厂进入 CONFIG_ERROR", page._state == CONFIG_ERROR)
        check("CONFIG_ERROR 未启动 Loader", page._loader is None)
        check("CONFIG_ERROR 搜索禁用", not page.search_btn.isEnabled())
    finally:
        page.deleteLater()
        app.processEvents()

    # 20 异步成功：下拉文本=name，userData=username，映射表正确
    raw = [
        {"username": "u_a", "name": "甲", "message_count": 3},
        {"username": "u_b", "name": "乙", "message_count": 5},
    ]
    factory = StubFactory(PlainDS(raw))
    page = SearchPage(data_source_factory=factory)
    try:
        wait_page_loader(page)
        combo = page.chat_combo
        check("20 首项全部会话", combo.itemData(0) is None)
        check("20 下拉文本为 name", combo.itemText(1) == "甲" and combo.itemText(2) == "乙")
        check("20 userData 为 username", combo.itemData(1) == "u_a" and combo.itemData(2) == "u_b")
        check("20 映射表正确", page._chat_map == {"u_a": "甲", "u_b": "乙"})
    finally:
        page.request_close()
        wait_page_loader(page)
        page.deleteLater()
        app.processEvents()

    # 重名显示名靠 username 区分
    raw = [
        {"username": "u_1", "name": "同名", "message_count": 1},
        {"username": "u_2", "name": "同名", "message_count": 1},
    ]
    page = SearchPage(data_source_factory=StubFactory(PlainDS(raw)))
    try:
        wait_page_loader(page)
        datas = [page.chat_combo.itemData(i) for i in range(1, page.chat_combo.count())]
        check("重名靠 username 区分", datas == ["u_1", "u_2"])
    finally:
        page.request_close()
        wait_page_loader(page)
        page.deleteLater()
        app.processEvents()

    # 34 全部记录无效 → EMPTY_CHATS，不是整体失败
    plain = PlainDS([None, {"username": "   "}, 123])
    page = SearchPage(data_source_factory=StubFactory(plain))
    try:
        wait_page_loader(page)
        check("34 无有效会话进入 EMPTY_CHATS", page._state == EMPTY_CHATS)
        check("34 仅保留全部会话", page.chat_combo.count() == 1)
    finally:
        page.request_close()
        wait_page_loader(page)
        page.deleteLater()
        app.processEvents()

    # 35 页面展示适配器 / Loader / 合计异常事件数
    adapter_diag = ChatListDiagnostics(invalid_records=1)
    mixed = [
        {"username": "s1", "name": "S", "message_count": 1},
        {"username": "", "name": "脏", "message_count": 1},
    ]
    page = SearchPage(data_source_factory=StubFactory(DiagDS(mixed, diag=adapter_diag)))
    try:
        wait_page_loader(page)
        check("35 状态含异常", page._state == READY_WITH_ANOMALIES)
        check("35 适配器异常数", page._adapter_anomalies == 1)
        check("35 Loader 异常数", page._loader_anomalies == 1)
        check("35 合计异常数", page._total_anomalies == 2)
    finally:
        page.request_close()
        wait_page_loader(page)
        page.deleteLater()
        app.processEvents()


def test_main_window_integration():
    print("\n[9.4.1] MainWindow 工厂注入集成（85）")
    raw = [{"username": "m1", "name": "主窗口会话", "message_count": 2}]
    factory = FakeIsolatedDataSourceFactory(raw_chats=raw)
    w = MainWindow(factory=factory)
    try:
        wait_page_loader(w.search)
        check("85 MainWindow 持有工厂", w._data_source_factory is factory)
        check("85 工厂注入 SearchPage", w.search._factory is factory)
        check("85 页面未进入 CONFIG_ERROR", w.search._state != CONFIG_ERROR)
        check("85 下拉已填充 username", w.search.chat_combo.itemData(1) == "m1")
        check("85 页面不持有数据源实例", not hasattr(w.search, "_ds"))
        check("85 MainWindow 不持有数据源实例", not hasattr(w, "_ds"))
    finally:
        w.search.request_close()
        wait_page_loader(w.search)
        w.close()
        app.processEvents()


class _BlockingDS:
    def __init__(self, gate):
        self._gate = gate

    def list_message_chats(self):
        self._gate.wait(3)
        return []

    def get_messages(self, *a, **k):
        return []


def test_close_protection():
    print("\n[9.4.1] Loader 最低关闭保护（87，真实 closeEvent 链路）")
    gate = threading.Event()

    class BlockingFactory:
        def create(self):
            return _BlockingDS(gate)

    w = MainWindow(factory=BlockingFactory())
    try:
        # 等待 Loader 真正进入运行态
        t0 = time.time()
        while time.time() - t0 < 5:
            app.processEvents()
            if w.search._loader is not None and w.search._loader.isRunning():
                break
            time.sleep(0.02)
        loader = w.search._loader
        check("87 Loader 已运行", loader is not None and loader.isRunning())

        closed = []
        orig = w.closeEvent

        def fake(event):
            orig(event)
            if event.isAccepted():
                closed.append(True)

        w.closeEvent = fake
        w.close()
        app.processEvents()

        # 阻塞门尚未释放：Loader 仍运行、未结束、Page 仍持有原引用
        check("87 运行中关闭被拦截", not closed)
        check("87 阻塞未释放时 Loader 仍在运行", loader.isRunning())
        check("87 阻塞未释放时 Loader 尚未结束", not loader.isFinished())
        check("87 Loader 引用未丢失", w.search._loader is loader)

        # 释放阻塞门，Loader 自然结束；有界 wait 确认结束
        gate.set()
        finished = loader.wait(5000)
        app.processEvents()
        check("87 Loader 有界等待自然结束", finished and loader.isFinished())
        check("87 Loader 自然结束后引用清理", w.search._loader is None)
    finally:
        gate.set()
        if w.search._loader is not None:
            w.search.request_close()
            wait_page_loader(w.search)
        w.close()
        app.processEvents()


# ---------- E2 最终修正：严格区分属性缺失与 AttributeError ----------
def test_strict_attribute_reading():
    print("\n[E2最终修正] 严格属性读取：缺失 / AttributeError / 其他异常 / 动态 __getattr__")

    # 测试 A：诊断接口 property getter 抛 AttributeError → 整体失败，不回退普通接口
    class DiagAttrAttributeError:
        def __init__(self, events):
            self.events = events
            self.close_calls = 0
            self.close_ident = None
            self.plain_calls = 0

        def list_message_chats(self):
            self.plain_calls += 1
            return [{"username": "a1", "name": "A", "message_count": 1}]

        @property
        def list_message_chats_with_diagnostics(self):
            raise AttributeError("诊断属性 getter AttributeError")

        def get_messages(self, *a, **k):
            return []

        def close(self):
            self.close_calls += 1
            self.close_ident = threading.get_ident()
            self.events.append("close")

    events = []
    ds = DiagAttrAttributeError(events)
    factory = RecFactory(ds)
    res = run_loader_recorded(factory, events)
    check("A 诊断属性 AttributeError 等待自然结束", res["wait_ok"] and res["loader"].isFinished())
    check("A 工厂成功创建数据源", factory.create_calls == 1)
    check("A 整体加载失败", res["failed"] is not None)
    check("A 未发 chats_ready", res["chats"] is None)
    check("A 未回退普通接口", ds.plain_calls == 0)
    check("A close 恰好一次", ds.close_calls == 1)
    check("A close 在工作线程", ds.close_ident is not None and ds.close_ident != MAIN_IDENT)

    # 测试 B：close property getter 抛 AttributeError → 记清理异常，业务仍成功
    class CloseAttrAttributeError:
        def __init__(self, events):
            self.events = events
            self.close_calls = 0

        def list_message_chats(self):
            events.append("read")
            return [{"username": "b1", "name": "B", "message_count": 1}]

        def list_message_chats_with_diagnostics(self):
            events.append("read")
            return [{"username": "b1", "name": "B", "message_count": 1}], ChatListDiagnostics()

        def get_messages(self, *a, **k):
            return []

        @property
        def close(self):
            raise AttributeError("close getter AttributeError")

    events = []
    ds = CloseAttrAttributeError(events)
    res = run_loader_recorded(RecFactory(ds), events)
    check("B close 属性 AttributeError 等待自然结束", res["wait_ok"] and res["loader"].isFinished())
    check("B 业务加载成功", res["failed"] is None and res["chats"] is not None)
    check("B 仍发 chats_ready", "chats_ready" in events)
    check("B 未发 load_failed", "load_failed" not in events)
    check("B 记录清理异常日志", len(res["logs"]) >= 1 and any("close" in m for m in res["logs"]))

    # 测试 C：基础接口 property getter 抛 AttributeError → 整体失败，已创建数据源仍 close
    class ListAttrError:
        def __init__(self, events):
            self.events = events
            self.close_calls = 0
            self.close_ident = None

        def get_messages(self, *a, **k):
            return []

        @property
        def list_message_chats(self):
            raise AttributeError("list_message_chats getter AttributeError")

        def close(self):
            self.close_calls += 1
            self.close_ident = threading.get_ident()
            self.events.append("close")

    class GetMessagesAttrError:
        def __init__(self, events):
            self.events = events
            self.close_calls = 0
            self.close_ident = None

        def list_message_chats(self):
            return [{"username": "c1", "name": "C", "message_count": 1}]

        @property
        def get_messages(self):
            raise AttributeError("get_messages getter AttributeError")

        def close(self):
            self.close_calls += 1
            self.close_ident = threading.get_ident()
            self.events.append("close")

    for which, cls in (("list_message_chats", ListAttrError),
                       ("get_messages", GetMessagesAttrError)):
        events = []
        ds = cls(events)
        res = run_loader_recorded(RecFactory(ds), events)
        check("C[%s] 整体加载失败" % which, res["failed"] is not None)
        check("C[%s] 数据源已创建并 close 一次" % which, ds.close_calls == 1)
        check("C[%s] close 在工作线程" % which,
              ds.close_ident is not None and ds.close_ident != MAIN_IDENT)
        check("C[%s] 未发 chats_ready" % which, res["chats"] is None)
        check("C[%s] 线程自然结束" % which, res["wait_ok"] and res["loader"].isFinished())

    # 测试 D：真正缺失诊断接口 → 识别为不存在，正常回退普通接口
    class PlainWithClose:
        def __init__(self, events):
            self.events = events
            self.list_calls = 0
            self.close_calls = 0
            self.close_ident = None

        def list_message_chats(self):
            self.list_calls += 1
            events.append("read")
            return [{"username": "d1", "name": "D", "message_count": 1}]

        def get_messages(self, *a, **k):
            return []

        def close(self):
            self.close_calls += 1
            self.close_ident = threading.get_ident()
            events.append("close")

    events = []
    ds = PlainWithClose(events)
    res = run_loader_recorded(RecFactory(ds), events)
    check("D 普通回退加载成功", res["failed"] is None and res["chats"] is not None)
    check("D 普通接口被调用一次", ds.list_calls == 1)
    check("D 适配器统计为零", res["diag"]["adapter"].total == 0)
    check("D 数据源正确关闭", ds.close_calls == 1)
    check("D 未误判诊断存在", "read" in events and "chats_ready" in events)

    # 测试 E：动态 __getattr__ 提供诊断接口 → 静态未找到仍正常读取并优先调用
    class DynamicDiagDS:
        def __init__(self, events):
            self.events = events
            self.close_calls = 0
            self.plain_calls = 0
            self._chats = [{"username": "e1", "name": "E", "message_count": 1}]

        def list_message_chats(self):
            self.plain_calls += 1
            events.append("read_plain")
            return [dict(c) for c in self._chats]

        def get_messages(self, *a, **k):
            return []

        def __getattr__(self, name):
            if name == "list_message_chats_with_diagnostics":
                def _diag():
                    events.append("read_diag")
                    return [dict(c) for c in self._chats], ChatListDiagnostics()
                return _diag
            raise AttributeError(name)

        def close(self):
            self.close_calls += 1
            events.append("close")

    events = []
    ds = DynamicDiagDS(events)
    res = run_loader_recorded(RecFactory(ds), events)
    check("E 动态诊断接口加载成功", res["failed"] is None and res["chats"] is not None)
    check("E 优先调用动态诊断接口", "read_diag" in events)
    check("E 未回退普通接口", ds.plain_calls == 0)
    check("E 数据源正确关闭", ds.close_calls == 1)
    check("E 线程自然结束", res["wait_ok"] and res["loader"].isFinished())


def main():
    test_loader_priority()
    test_loader_validation()
    test_loader_instance_and_diag_checks()
    test_lifecycle_success()
    test_lifecycle_failure_closes()
    test_close_variants()
    test_cancel_before_start()
    test_cancel_during_create()
    test_cancel_during_list()
    test_strict_attribute_reading()
    test_page_config_and_async()
    test_main_window_integration()
    test_close_protection()

    print("\n结果: %d passed, %d failed" % (PASSED, FAILED))
    return FAILED


if __name__ == "__main__":
    sys.exit(main())
