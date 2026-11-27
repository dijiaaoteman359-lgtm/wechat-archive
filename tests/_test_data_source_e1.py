# -*- coding: utf-8 -*-
"""E1 数据源适配层独立测试（测试 1—14，纯内存 Fake，不连接真实数据库）。

运行方式：在项目根目录执行 ``python _test_data_source_e1.py``。
本文件只验证 E1 的 Protocol、诊断结构、Fake 数据源与工厂骨架；
不使用尚未实施的 ChatListLoader / SearchWorker 真实组件。
"""
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from search import search_all_chats  # noqa: E402

from gui.data_source.protocol import (  # noqa: E402
    ChatDataSource,
    ChatListDiagnostics,
    ClosableDataSource,
    DataSourceFactory,
)
from gui.data_source.fake import (  # noqa: E402
    FakeChatDataSource,
    FakeIsolatedDataSourceFactory,
    FakeSharedDataSourceFactory,
)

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


# ---------------------------------------------------------------------------
# 测试数据：覆盖五类异常口径
# ---------------------------------------------------------------------------
RAW_CHATS = [
    {"username": " u1 ", "name": "张三", "message_count": 3, "md5": "a"},   # 有效
    {"username": "u2", "name": None, "message_count": 2},                   # 有效，name 回退
    None,                                                                    # invalid_records
    {"username": "  ", "name": "x"},                                       # invalid_username（空白）
    {"username": 123, "name": "x"},                                        # invalid_username（非字符串）
    {"username": "u1", "name": "李四", "message_count": 5},                # duplicate_username
    {"username": "u3", "name": 42, "message_count": 1},                    # invalid_name
    {"username": "u4", "name": "   ", "message_count": 0},                 # 有效，空白 name 回退
    {"username": "u5", "message_count": True},                              # invalid_message_count（bool）
    {"username": "u6", "message_count": -2},                                # invalid_message_count（负数）
    {"username": "u7", "message_count": "5"},                              # invalid_message_count（类型）
    {"username": "u8"},                                                     # 有效，message_count 缺失补 0
    {"username": "u2", "name": 5, "message_count": -1},                    # 重复 + invalid_name + invalid_mc
]

MESSAGES = {
    "u1": [
        {"local_id": 1, "shard": "s.db", "type": "text",
         "content": "hello world", "sender_username": "张三",
         "create_time": 1700000000},
    ],
    "u2": [],
    "u3": [],
    "u4": [],
    "u5": [],
    "u6": [],
    "u7": [],
    "u8": [],
}

# 嵌套可变对象夹具：md5 为字典，用于验证接口不泄漏内部可变引用。
NESTED_CHATS = [
    {"username": "u1", "name": "测试会话", "message_count": 1,
     "md5": {"parts": ["original"]}},
]
NESTED_MESSAGES = {
    "u1": [
        {"local_id": 1, "shard": "n.db", "type": "text",
         "content": "nested probe", "sender_username": "测试会话",
         "create_time": 1700000001},
    ],
}

EXPECTED_USERS = {"u1", "u2", "u3", "u4", "u5", "u6", "u7", "u8"}
EXPECTED_DIAG = ChatListDiagnostics(
    invalid_records=1,
    invalid_username=2,
    duplicate_username=2,
    invalid_name=2,
    invalid_message_count=4,
)


# ---------------------------------------------------------------------------
# 测试 1：Fake 适配器满足 ChatDataSource，普通列表返回规范化有效唯一 username
# ---------------------------------------------------------------------------
print("\n[测试 1] Fake 适配器 ChatDataSource 契约")
ds = FakeChatDataSource(RAW_CHATS, MESSAGES)
check("1.1 结构上满足 ChatDataSource", isinstance(ds, ChatDataSource))
check("1.2 具备 list_message_chats", callable(getattr(ds, "list_message_chats", None)))
check("1.3 具备 get_messages", callable(getattr(ds, "get_messages", None)))
chats = ds.list_message_chats()
check("1.4 返回 list[dict]", isinstance(chats, list) and all(isinstance(c, dict) for c in chats))
users = [c["username"] for c in chats]
check("1.5 username 已 strip 规范化", users == [u.strip() for u in users])
check("1.6 username 唯一", len(users) == len(set(users)))
check("1.7 有效会话集合符合预期", set(users) == EXPECTED_USERS)
check("1.8 无空白/空 username", all(u != "" for u in users))


# ---------------------------------------------------------------------------
# 测试 2：Fake 工厂多次 create 与声明的共享/隔离策略一致
# ---------------------------------------------------------------------------
print("\n[测试 2] 工厂策略与实际行为一致")
iso = FakeIsolatedDataSourceFactory(RAW_CHATS, MESSAGES)
shared = FakeSharedDataSourceFactory(RAW_CHATS, MESSAGES)
check("2.1 隔离工厂声明 isolated", iso.share_policy == "isolated")
check("2.2 共享工厂声明 shared", shared.share_policy == "shared")
a = iso.create()
b = iso.create()
check("2.3 隔离工厂两次 create 为不同实例", a is not b)
c = shared.create()
d = shared.create()
check("2.4 共享工厂两次 create 为同一实例", c is d)
check("2.5 隔离工厂满足 DataSourceFactory 结构", callable(getattr(iso, "create", None)))
check("2.6 共享工厂满足 DataSourceFactory 结构", callable(getattr(shared, "create", None)))


# ---------------------------------------------------------------------------
# 测试 3：隔离工厂并发 create 不产生竞争，不访问 GUI
# ---------------------------------------------------------------------------
print("\n[测试 3] 隔离工厂并发 create")
results = []
errors = []
barrier = threading.Barrier(2)


def worker(factory, bag):
    try:
        barrier.wait()
        bag.append(factory.create())
    except Exception as exc:  # noqa: BLE001 - 测试记录并发异常
        errors.append(exc)


t1 = threading.Thread(target=worker, args=(iso, results))
t2 = threading.Thread(target=worker, args=(iso, results))
t1.start()
t2.start()
t1.join()
t2.join()
check("3.1 并发 create 无异常", not errors, repr(errors))
check("3.2 并发取得两个实例", len(results) == 2)
check("3.3 并发实例互不相同", results[0] is not results[1])
import gui.data_source as ds_pkg  # noqa: E402
check("3.4 适配层未导入 GUI 控件/Worker 依赖",
      "gui.workers" not in sys.modules and "PySide6" not in sys.modules)


# ---------------------------------------------------------------------------
# 测试 4：两个独立后台任务消费者（测试替身）各自独立 create，只使用自己的引用
# ---------------------------------------------------------------------------
print("\n[测试 4] 独立替身消费者引用隔离")


class DoubleConsumer:
    """测试替身消费者：各自调用工厂 create，只持有自己取得的引用。"""

    def __init__(self, factory):
        self.ds = factory.create()


consumer_a = DoubleConsumer(iso)
consumer_b = DoubleConsumer(iso)
check("4.1 两个消费者各自取得实例", consumer_a.ds is not None and consumer_b.ds is not None)
check("4.2 隔离策略下未跨任务借用引用", consumer_a.ds is not consumer_b.ds)
check("4.3 消费者未直接持有工厂外的数据源实例",
      all(not isinstance(x, FakeChatDataSource) for x in (iso._raw_chats, iso._messages)))


# ---------------------------------------------------------------------------
# 测试 5：Fake 共享工厂实例不可变/无共享可变状态/无外部资源/线程安全/无线程亲和
# ---------------------------------------------------------------------------
print("\n[测试 5] 共享实例安全属性")
shared_ds = shared.create()
check("5.1 共享实例不提供 close", not hasattr(shared_ds, "close"))
check("5.2 内部会话为元组（不可变序列）", isinstance(shared_ds._chats, tuple))
check("5.3 内部消息为元组", all(isinstance(v, tuple) for v in shared_ds._messages.values()))
check("5.4 诊断结构为 frozen dataclass", isinstance(shared_ds._diagnostics, ChatListDiagnostics))
snapshot = shared_ds.list_message_chats()
snapshot.append({"username": "mutated"})
check("5.5 返回列表为防御性拷贝，不影响内部状态",
      len(shared_ds.list_message_chats()) == len(EXPECTED_USERS))
resource_keys = ("connection", "handle", "socket", "file", "cursor", "cache")
leaked = [k for k in dir(shared_ds) if any(r in k.lower() for r in resource_keys)]
check("5.6 无外部资源/游标/可变缓存属性", not leaked, str(leaked))
check("5.7 实例不绑定特定线程", getattr(shared_ds, "thread", None) is None)


# ---------------------------------------------------------------------------
# 测试 6：Fake 共享例外（替身消费者各自 create，即使同一对象也只用自己的返回引用）
# ---------------------------------------------------------------------------
print("\n[测试 6] 共享例外替身消费者")
sa = DoubleConsumer(shared)
sb = DoubleConsumer(shared)
check("6.1 共享策略下两消费者取得同一对象", sa.ds is sb.ds)
check("6.2 每个消费者均通过自身 create 取得引用", sa.ds is shared.create() and sb.ds is shared.create())


# ---------------------------------------------------------------------------
# 测试 7：默认隔离工厂不同任务取得不同实例，实例不跨线程使用
# ---------------------------------------------------------------------------
print("\n[测试 7] 默认隔离策略")
iso_x = iso.create()
iso_y = iso.create()
check("7.1 默认隔离返回不同实例", iso_x is not iso_y)
check("7.2 隔离实例列表内容一致但相互独立",
      [c["username"] for c in iso_x.list_message_chats()]
      == [c["username"] for c in iso_y.list_message_chats()])
iso_x.list_message_chats().append({"username": "x"})
check("7.3 修改一方返回列表不影响另一方",
      len(iso_y.list_message_chats()) == len(EXPECTED_USERS))


# ---------------------------------------------------------------------------
# 测试 8：普通列表接口符合 search.py 兼容契约
# ---------------------------------------------------------------------------
print("\n[测试 8] 普通接口与 search.py 兼容")
plain = ds.list_message_chats()
check("8.1 普通接口返回 list[dict]", isinstance(plain, list))
check("8.2 每条含 username 与 name",
      all("username" in c and "name" in c for c in plain))
check("8.3 普通接口不返回诊断对象",
      not any(isinstance(c, ChatListDiagnostics) for c in plain))
result = search_all_chats(ds, "hello")
check("8.4 search_all_chats 可基于普通接口运行", result["error"] is None)
check("8.5 命中 u1 一条", result["matched"] == 1 and result["results"][0]["username"] == "u1")
check("8.6 无失败会话", result["failed_chats"] == [])
msg = ds.get_messages("u1", limit=20, offset=0)
check("8.7 消息字段兼容 search.py 读取键",
      all(k in msg[0] for k in ("create_time", "content", "type",
                                "sender_username", "local_id", "shard")))


# ---------------------------------------------------------------------------
# 测试 9：诊断接口返回规范化列表与准确的五类统计
# ---------------------------------------------------------------------------
print("\n[测试 9] 诊断接口五类统计")
diag_chats, diag = ds.list_message_chats_with_diagnostics()
check("9.1 返回二元组（列表, 诊断结构）", isinstance(diag_chats, list)
      and isinstance(diag, ChatListDiagnostics))
check("9.2 invalid_records 准确", diag.invalid_records == EXPECTED_DIAG.invalid_records)
check("9.3 invalid_username 准确", diag.invalid_username == EXPECTED_DIAG.invalid_username)
check("9.4 duplicate_username 准确", diag.duplicate_username == EXPECTED_DIAG.duplicate_username)
check("9.5 invalid_name 准确", diag.invalid_name == EXPECTED_DIAG.invalid_name)
check("9.6 invalid_message_count 准确",
      diag.invalid_message_count == EXPECTED_DIAG.invalid_message_count)
check("9.7 total 为五类之和", diag.total == EXPECTED_DIAG.total)
check("9.8 统计字段均为非负整数且排除 bool",
      all(isinstance(getattr(diag, f), int) and not isinstance(getattr(diag, f), bool)
          and getattr(diag, f) >= 0
          for f in ("invalid_records", "invalid_username", "duplicate_username",
                    "invalid_name", "invalid_message_count")))
check("9.9 诊断接口结构具备可调用诊断方法",
      callable(getattr(ds, "list_message_chats_with_diagnostics", None)))


# ---------------------------------------------------------------------------
# 测试 10：普通接口与诊断接口使用相同规范化规则，有效会话集合一致
# ---------------------------------------------------------------------------
print("\n[测试 10] 两接口有效会话集合一致")
plain_users = {c["username"] for c in ds.list_message_chats()}
diag_users = {c["username"] for c in diag_chats}
check("10.1 两接口 username 集合一致", plain_users == diag_users == EXPECTED_USERS)
plain_map = {c["username"]: c for c in ds.list_message_chats()}
diag_map = {c["username"]: c for c in diag_chats}
check("10.2 两接口展示名一致",
      all(plain_map[u]["name"] == diag_map[u]["name"] for u in plain_users))
check("10.3 两接口 message_count 一致",
      all(plain_map[u]["message_count"] == diag_map[u]["message_count"] for u in plain_users))


# ---------------------------------------------------------------------------
# 测试 11：普通接口嵌套可变对象防御性拷贝
# ---------------------------------------------------------------------------
print("\n[测试 11] 普通接口嵌套可变对象防御性拷贝")
nested_ds = FakeChatDataSource(NESTED_CHATS, NESTED_MESSAGES)
plain_n = nested_ds.list_message_chats()
plain_n[0]["md5"]["parts"].append("hacked")
plain_n[0]["md5"]["parts"] = ["replaced"]
plain_n[0]["md5"] = {"parts": ["replaced-top"]}
again_plain = nested_ds.list_message_chats()
check("11.1 普通接口二次读取嵌套 md5 未被污染",
      again_plain[0]["md5"] == {"parts": ["original"]})


# ---------------------------------------------------------------------------
# 测试 12：诊断接口嵌套可变对象防御性拷贝
# ---------------------------------------------------------------------------
print("\n[测试 12] 诊断接口嵌套可变对象防御性拷贝")
diag_n, _ = nested_ds.list_message_chats_with_diagnostics()
diag_n[0]["md5"]["parts"].append("hacked")
diag_n[0]["md5"]["parts"] = ["replaced"]
diag_n2, _ = nested_ds.list_message_chats_with_diagnostics()
check("12.1 诊断接口二次读取嵌套 md5 未被污染",
      diag_n2[0]["md5"] == {"parts": ["original"]})


# ---------------------------------------------------------------------------
# 测试 13：共享工厂两消费者修改返回数据互不影响
# ---------------------------------------------------------------------------
print("\n[测试 13] 共享消费者嵌套数据互不污染")
shared_nested = FakeSharedDataSourceFactory(NESTED_CHATS, NESTED_MESSAGES)
na = DoubleConsumer(shared_nested)
nb = DoubleConsumer(shared_nested)
na.ds.list_message_chats()[0]["md5"]["parts"].append("hacked-by-a")
check("13.1 消费者 A 修改返回数据不影响消费者 B 再次读取",
      nb.ds.list_message_chats()[0]["md5"] == {"parts": ["original"]})
check("13.2 两消费者为同一共享对象", na.ds is nb.ds)


# ---------------------------------------------------------------------------
# 测试 14：共享工厂并发 create 与共享实例并发读取
# ---------------------------------------------------------------------------
print("\n[测试 14] 共享工厂并发 create 与并发读取")
shared_conc = FakeSharedDataSourceFactory(NESTED_CHATS, NESTED_MESSAGES)
conc_results = []
conc_errors = []
conc_barrier = threading.Barrier(2)


def shared_worker(bag):
    try:
        conc_barrier.wait()
        ds_ref = shared_conc.create()
        chats_ref = ds_ref.list_message_chats()
        msgs_ref = ds_ref.get_messages("u1", limit=20, offset=0)
        bag.append((ds_ref, chats_ref, msgs_ref))
    except Exception as exc:  # noqa: BLE001 - 测试记录并发异常
        conc_errors.append(exc)


conc_threads = [threading.Thread(target=shared_worker, args=(conc_results,)) for _ in range(2)]
for t in conc_threads:
    t.start()
for t in conc_threads:
    t.join()
check("14.1 共享工厂并发 create 无异常", not conc_errors, repr(conc_errors))
check("14.2 两线程均取得实例", len(conc_results) == 2)
check("14.3 并发取得实例身份相同（shared）",
      conc_results[0][0] is conc_results[1][0])
check("14.4 并发读取会话列表无异常且内容一致",
      len(conc_results[0][1]) == 1 and len(conc_results[1][1]) == 1
      and conc_results[0][1][0]["username"] == "u1"
      and conc_results[1][1][0]["username"] == "u1")
check("14.5 并发读取消息无异常且未互相污染",
      len(conc_results[0][2]) == 1 and len(conc_results[1][2]) == 1
      and conc_results[0][2][0]["content"] == "nested probe"
      and conc_results[1][2][0]["content"] == "nested probe")
check("14.6 并发读取未导入 GUI/Worker",
      "gui.workers" not in sys.modules and "PySide6" not in sys.modules)


# ---------------------------------------------------------------------------
# 附加静态约束：ClosableDataSource 不得用于 isinstance 运行时检查
# ---------------------------------------------------------------------------
print("\n[静态约束] 关闭能力运行时检查")
check("S.1 ClosableDataSource 未被声明为 runtime_checkable",
      not getattr(ClosableDataSource, "__runtime_checkable__", False))
close_method = getattr(ds, "close", None)
check("S.2 Fake 共享/隔离实例无可调用 close（由 getattr+callable 判断）",
      close_method is None or not callable(close_method))

print("\n结果: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
