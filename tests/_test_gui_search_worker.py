# -*- coding: utf-8 -*-
"""SearchWorker 工厂化独立测试（E3）。真实 QApplication + 真实 QThread.start()。

覆盖：工厂线程内 create/关闭、数据源契约、username 稳定标识、取消协作、
部分失败、演示路径删除、服务层委托与线程 ident 证据。
"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"
import sys, threading, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication
from gui.workers.search_worker import SearchWorker

passed = failed = 0
def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1; print("  OK  %s" % name)
    else:
        failed += 1; print("  FAIL %s  %s  %s" % (name, detail, ""))


def msg(local_id, content, ts, sender="张三", mtype="text"):
    return {"local_id": local_id, "shard": "s.db", "type": mtype,
            "content": content, "sender_username": sender, "create_time": ts}


class RecDS:
    """记录调用次数、会话、线程 ident 与关闭次数的内存数据源。"""
    def __init__(self, chats, factory):
        self._chats = chats
        self._factory = factory
        self.list_calls = 0
        self.msg_calls = 0
        self.per_user = {}
        self.close_calls = 0
        self.list_thread = None
        self.msg_thread = None
        self.close_thread = None

    def list_message_chats(self):
        self.list_calls += 1
        self.list_thread = threading.get_ident()
        if self._factory is not None:
            self._factory.list_threads.append(threading.get_ident())
        return [{"username": u, "name": v.get("name") or u}
                for u, v in self._chats.items()]

    def get_messages(self, user, limit=1000, offset=0):
        self.msg_calls += 1
        self.msg_thread = threading.get_ident()
        self.per_user[user] = self.per_user.get(user, 0) + 1
        c = self._chats.get(user)
        if c is None:
            raise OSError("unknown user")
        if c.get("fail_all"):
            raise OSError("read fail")
        if offset in c.get("fail_pages", set()):
            raise OSError("page read fail")
        return c["msgs"][offset:offset + limit]

    def close(self):
        self.close_calls += 1
        self.close_thread = threading.get_ident()


class RecFactory:
    """隔离策略测试工厂：每次 create() 返回独立 RecDS，记录 create 次数与线程。"""
    def __init__(self, chats):
        self._chats = chats
        self.create_calls = 0
        self.create_threads = []
        self.list_threads = []
        self.instances = []
        self.create_exc = None
        self.return_none = False

    def create(self):
        self.create_calls += 1
        self.create_threads.append(threading.get_ident())
        if self.create_exc is not None:
            raise self.create_exc
        ds = RecDS(self._chats, self)
        if self.return_none:
            return None
        self.instances.append(ds)
        return ds


class FixedFactory:
    """接收数据源 builder 的工厂：create() 在 Worker 线程内调用，内部新建实例。

    builder 是无参可调用，``create()`` 记录创建实例与线程 ident 后返回新实例；
    用于契约异常/关闭行为用例，证明实例由工厂在工作线程内产出。
    """
    def __init__(self, builder):
        self._builder = builder
        self.create_calls = 0
        self.create_threads = []
        self.instances = []

    def create(self):
        self.create_calls += 1
        self.create_threads.append(threading.get_ident())
        ds = self._builder()
        self.instances.append(ds)
        return ds


class BlockingDS(RecDS):
    """在指定会话 get_messages 处阻塞，直到 release 置位。"""
    def __init__(self, chats, factory, entered, release, block_user):
        super().__init__(chats, factory)
        self.entered = entered
        self.release = release
        self.block_user = block_user

    def get_messages(self, user, limit=1000, offset=0):
        if user == self.block_user:
            self.entered.set()
            if not self.release.wait(3.0):
                raise OSError("release timeout")
        return super().get_messages(user, limit=limit, offset=offset)


class BlockingFactory(RecFactory):
    def __init__(self, chats, entered, release, block_user):
        super().__init__(chats)
        self._entered = entered
        self._release = release
        self._block_user = block_user

    def create(self):
        self.create_calls += 1
        self.create_threads.append(threading.get_ident())
        ds = BlockingDS(self._chats, self, self._entered,
                        self._release, self._block_user)
        self.instances.append(ds)
        return ds


class Rec:
    def __init__(self, worker):
        self.results = []
        self.finished = []
        self.failed = []
        self.cancelled = 0
        self.logs = []
        self.progress = []
        worker.result_ready.connect(lambda r: self.results.append(r))
        worker.finished_ok.connect(lambda d: self.finished.append(d))
        worker.failed.connect(lambda e: self.failed.append(e))
        worker.cancelled.connect(self._on_cancel)
        worker.log.connect(lambda m: self.logs.append(m))
        worker.progress.connect(lambda cur, total: self.progress.append((cur, total)))

    def _on_cancel(self):
        self.cancelled += 1


base = int(datetime.datetime(2026, 1, 1).timestamp())
app = QApplication.instance() or QApplication([])
main_ident = threading.get_ident()


def run_worker(worker, timeout=5000):
    worker.start()
    finished = worker.wait(timeout)  # QThread.wait 参数为毫秒
    app.processEvents()
    if not finished or not worker.isFinished():
        check("线程在超时内正常结束", False,
              "wait=%s isFinished=%s" % (finished, worker.isFinished()))
        return False
    check("线程在超时内正常结束", True)
    return True


def safe_cleanup(worker, timeout=3000):
    if worker.isRunning():
        finished = worker.wait(timeout)  # QThread.wait 参数为毫秒
        app.processEvents()
        if not finished or not worker.isFinished():
            check("线程最终结束后再清理", False, "仍在运行，未调用 deleteLater")
            return False
    check("线程已结束，安全清理", True)
    worker.deleteLater()
    return True


def main():
    # 1. 正常搜索（全部会话，总数未知）：只发一次 (0,0)，工厂 create 一次
    fac = RecFactory({"u1": {"name": "张三", "msgs": [msg(1, "开会 hello", base),
                                                     msg(2, "无关", base + 100)]}})
    w = SearchWorker("hello", None, data_source_factory=fac)
    rec = Rec(w)
    if run_worker(w):
        ds = fac.instances[0]
        check("正常搜索命中", len(rec.results) == 1 and rec.results[0][0]["content"] == "开会 hello")
        check("正常完成发 finished_ok", len(rec.finished) == 1 and rec.finished[0]["matched"] == 1)
        check("工厂 create 恰好一次", fac.create_calls == 1)
        check("create 在 Worker 工作线程", fac.create_threads[0] != main_ident)
        check("list_message_chats 在工作线程", ds.list_thread == fac.create_threads[0])
        check("get_messages 在工作线程", ds.msg_thread == fac.create_threads[0])
        check("close 在工作线程", ds.close_thread == fac.create_threads[0])
        check("各环节线程均非主线程",
              ds.list_thread != main_ident and ds.msg_thread != main_ident
              and ds.close_thread != main_ident)
        check("数据源在工作线程使用", ds.msg_calls > 0)
        check("无失败/取消", not rec.failed and rec.cancelled == 0)
        check("总数未知只发一次 (0,0)", rec.progress == [(0, 0)])
        check("数据源 close 恰好一次", ds.close_calls == 1)
    safe_cleanup(w)

    # 2. 无匹配：正常完成，结果为空，不发结果列表
    fac2 = RecFactory({"u1": {"name": "张三", "msgs": [msg(1, "无关", base)]}})
    w = SearchWorker("不存在词", None, data_source_factory=fac2)
    rec = Rec(w)
    if run_worker(w):
        check("无匹配不发结果列表", rec.results == [])
        check("无匹配 finished_ok matched=0", rec.finished and rec.finished[0]["matched"] == 0)
        check("无匹配数据源已关闭", fac2.instances[0].close_calls == 1)
    safe_cleanup(w)

    # 3. 空关键词：输入错误，不创建数据源、不查数据源，经统一 finally 后发一次 failed
    fac3 = RecFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    w = SearchWorker("   ", None, data_source_factory=fac3)
    rec = Rec(w)
    if run_worker(w):
        check("空关键词报告输入错误", rec.failed == ["empty keyword"])
        check("空关键词未调用 create", fac3.create_calls == 0)
        check("空关键词无成功/取消信号", not rec.finished and rec.cancelled == 0)
        check("空关键词无进度/结果信号", rec.progress == [] and rec.results == [])
    safe_cleanup(w)

    # 4. 多会话合并（全部会话，总数未知）
    fac4 = RecFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello 早", base)]},
                       "u2": {"name": "李四", "msgs": [msg(2, "hello 晚", base + 86400)]}})
    w = SearchWorker("hello", None, data_source_factory=fac4)
    rec = Rec(w)
    if run_worker(w):
        check("多会话合并 2 条", rec.results and len(rec.results[0]) == 2)
        check("时间倒序", rec.results[0][0]["time"] == base + 86400)
    safe_cleanup(w)

    # 5. 指定会话：传 {username,name}，总数已知，完成后发 (total,total)
    fac5 = RecFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]},
                       "u2": {"name": "李四", "msgs": [msg(2, "hello", base + 1)]}})
    chats5 = [{"username": "u1", "name": "张三"}]
    w = SearchWorker("hello", chats5, data_source_factory=fac5)
    rec = Rec(w)
    if run_worker(w):
        ds5 = fac5.instances[0]
        check("指定会话命中 1 条", rec.results and len(rec.results[0]) == 1)
        check("已知总数完成进度 (1,1)", rec.progress[-1] == (1, 1))
        check("未查询其他会话", "u2" not in ds5.per_user)
        check("搜索标识为 username", "u1" in ds5.per_user)
        check("指定会话未调用 list_message_chats", ds5.list_calls == 0)
        check("指定会话 create==get_messages==close 线程",
              ds5.msg_thread == ds5.close_thread == fac5.create_threads[0])
        check("指定会话工作线程非主线程",
              fac5.create_threads[0] != main_ident and ds5.msg_thread != main_ident)
    safe_cleanup(w)

    # 6. 三会话中只选一个：结果与数据源调用均不含其他会话
    fac6 = RecFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]},
                       "u2": {"name": "李四", "msgs": [msg(2, "hello", base + 1)]},
                       "u3": {"name": "王五", "msgs": [msg(3, "hello", base + 2)]}})
    chats6 = [{"username": "u2", "name": "李四"}]
    w = SearchWorker("hello", chats6, data_source_factory=fac6)
    rec = Rec(w)
    if run_worker(w):
        chats_found = {r["chat"] for r in rec.results[0]} if rec.results else set()
        check("只命中选中会话", chats_found == {"李四"})
        check("未搜索未选中会话", set(fac6.instances[0].per_user.keys()) == {"u2"})
    safe_cleanup(w)

    # 7. 重名显示名不混淆：两个 username 同名“张三”，按 username 选中 u2
    fac7 = RecFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello A", base)]},
                       "u2": {"name": "张三", "msgs": [msg(2, "hello B", base + 1)]}})
    chats7 = [{"username": "u2", "name": "张三"}]
    w = SearchWorker("hello", chats7, data_source_factory=fac7)
    rec = Rec(w)
    if run_worker(w):
        check("重名只命中选中 username", set(fac7.instances[0].per_user.keys()) == {"u2"})
        check("结果 username 为 u2", rec.results and rec.results[0][0]["username"] == "u2")
    safe_cleanup(w)

    # 8. 单会话读取失败：保留已有结果，标记部分失败
    fac8 = RecFactory({"u1": {"name": "失败会话", "msgs": [], "fail_all": True},
                       "u2": {"name": "成功会话", "msgs": [msg(2, "hello", base)]}})
    w = SearchWorker("hello", None, data_source_factory=fac8)
    rec = Rec(w)
    if run_worker(w):
        check("部分失败保留成功结果", rec.results and len(rec.results[0]) == 1)
        check("部分失败 finished_ok 带 partial", rec.finished and rec.finished[0].get("partial") is True)
        check("部分失败记录 failed_chats", rec.finished[0].get("failed_chats") == ["u1"])
        check("部分失败有日志提示", any("失败" in m for m in rec.logs))
        check("部分失败不算整体失败", not rec.failed)
    safe_cleanup(w)

    # 9. 数据源接口抛异常：报告失败，数据源仍被关闭（builder 在 Worker 线程内新建）
    class BadDS:
        def list_message_chats(self):
            raise OSError("db open fail")
        def get_messages(self, user, limit=1000, offset=0):
            raise OSError("db open fail")
        def close(self):
            self.closed = True
    w = SearchWorker("hello", None, data_source_factory=FixedFactory(lambda: BadDS()))
    rec = Rec(w)
    if run_worker(w):
        bad = w._factory.instances[0]
        check("数据源异常走 failed", len(rec.failed) == 1)
        check("数据源异常无成功信号", not rec.finished and rec.cancelled == 0)
        check("异常路径数据源已关闭", getattr(bad, "closed", False))
    safe_cleanup(w)

    # 10. 会话之间取消：当前会话完成后停止，回传已有结果，不发成功信号/完整进度
    ev = threading.Event()
    fac10 = RecFactory({"u1": {"name": "A", "msgs": [msg(1, "hello", base)]},
                         "u2": {"name": "B", "msgs": [msg(2, "hello", base + 1)]}})
    orig = RecDS.get_messages
    def get_with_cancel(self, user, limit=1000, offset=0):
        if user == "u1":
            ev.set()
        return orig(self, user, limit=limit, offset=offset)
    RecDS.get_messages = get_with_cancel
    w = SearchWorker("hello", None, data_source_factory=fac10)
    w._cancel = ev
    rec = Rec(w)
    if run_worker(w):
        check("会话间取消保留首会话结果", rec.results and len(rec.results[0]) == 1)
        check("取消信号发出", rec.cancelled == 1)
        check("取消后不发完整成功", not rec.finished)
        check("取消不报告完整进度", (2, 2) not in rec.progress)
    RecDS.get_messages = orig
    safe_cleanup(w)

    # 11. 开始前已取消：不创建数据源、不启动实际搜索
    ev11 = threading.Event(); ev11.set()
    fac11 = RecFactory({"u1": {"name": "A", "msgs": [msg(1, "hello", base)]}})
    w = SearchWorker("hello", None, data_source_factory=fac11)
    w._cancel = ev11
    rec = Rec(w)
    if run_worker(w):
        check("前置取消未调用 create", fac11.create_calls == 0)
        check("前置取消发 cancelled", rec.cancelled == 1 and not rec.finished)
        check("前置取消无进度/结果", rec.progress == [] and rec.results == [])
    safe_cleanup(w)

    # 12. 运行期间取消：阻塞式数据源 + 双 Event，finally 保证释放与等待
    entered = threading.Event()
    release = threading.Event()
    fac12 = BlockingFactory({"u1": {"name": "A", "msgs": [msg(1, "hello", base)]},
                             "u2": {"name": "B", "msgs": [msg(2, "hello", base + 1)]}},
                            entered, release, "u1")
    w = SearchWorker("hello", None, data_source_factory=fac12)
    rec = Rec(w)
    w.start()
    entered_ok = entered.wait(3.0)
    try:
        check("Worker 进入数据源调用", entered_ok)
        if entered_ok:
            w.cancel()
    finally:
        release.set()
        if not w.isFinished():
            w.wait(3000)  # QThread.wait 参数为毫秒
        app.processEvents()
    if entered_ok:
        check("运行期间取消后线程结束", w.isFinished())
        check("取消信号恰好一次", rec.cancelled == 1)
        check("运行期间取消不发 finished_ok", not rec.finished)
        check("运行期间取消无完整进度", not any(p[0] == p[1] != 0 for p in rec.progress))
        check("当前会话结果保留", rec.results and len(rec.results[0]) == 1
              and rec.results[0][0]["chat"] == "A")
        check("取消后未处理第二会话", "u2" not in fac12.instances[0].per_user)
        check("取消路径数据源已关闭", fac12.instances[0].close_calls == 1)
    safe_cleanup(w)

    # 13. 连续两个 Worker：隔离工厂返回不同实例，互不冲突
    fac13 = RecFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    for i in range(2):
        w = SearchWorker("hello", None, data_source_factory=fac13)
        rec = Rec(w)
        if run_worker(w):
            check("第 %d 个 Worker 成功" % (i + 1), rec.finished and rec.finished[0]["matched"] == 1)
        safe_cleanup(w)
    check("两次搜索 create 两次", fac13.create_calls == 2)
    check("两次搜索为不同数据源实例", len({id(d) for d in fac13.instances}) == 2)

    # 14. Worker 委托 search_all_chats，未在内部复制搜索逻辑
    import gui.workers.search_worker as sw_mod
    spy = {"calls": 0}
    orig_call = sw_mod.search_all_chats
    def spy_call(db, keyword, **kw):
        spy["calls"] += 1
        return orig_call(db, keyword, **kw)
    sw_mod.search_all_chats = spy_call
    fac14 = RecFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    w = SearchWorker("hello", None, data_source_factory=fac14)
    rec = Rec(w)
    if run_worker(w):
        check("Worker 调用 search_all_chats", spy["calls"] == 1)
        check("结果来自服务层", rec.finished and rec.finished[0]["matched"] == 1)
    sw_mod.search_all_chats = orig_call
    safe_cleanup(w)

    # 15. 工厂 create 抛异常：正确失败，不产生伪造结果
    fac15 = RecFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    fac15.create_exc = OSError("factory boom")
    w = SearchWorker("hello", None, data_source_factory=fac15)
    rec = Rec(w)
    if run_worker(w):
        check("create 异常走 failed", len(rec.failed) == 1)
        check("create 异常无成功/取消", not rec.finished and rec.cancelled == 0)
        check("create 异常无数据源实例", fac15.instances == [])
    safe_cleanup(w)

    # 16. 工厂返回 None：正确失败
    fac16 = RecFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    fac16.return_none = True
    w = SearchWorker("hello", None, data_source_factory=fac16)
    rec = Rec(w)
    if run_worker(w):
        check("create 返回 None 走 failed", len(rec.failed) == 1)
        check("None 工厂无成功信号", not rec.finished and rec.cancelled == 0)
    safe_cleanup(w)

    # 17. 基础接口缺失：不调用 search.py，已创建数据源仍被关闭
    class NoGetDS:
        def __init__(self):
            self.close_calls = 0
        def list_message_chats(self):
            return []
        def close(self):
            self.close_calls += 1
    w = SearchWorker("hello", None, data_source_factory=FixedFactory(NoGetDS))
    rec = Rec(w)
    if run_worker(w):
        no_get = w._factory.instances[0]
        check("缺少 get_messages 走 failed", len(rec.failed) == 1)
        check("契约失败未调用服务", not rec.finished and rec.cancelled == 0)
        check("契约失败数据源已关闭", no_get.close_calls == 1)
    safe_cleanup(w)

    # 18. 基础接口 property getter 抛 AttributeError：不误判为普通缺失
    class PropAttrDS:
        def __init__(self):
            self.close_calls = 0
        def list_message_chats(self):
            return []
        @property
        def get_messages(self):
            raise AttributeError("descriptor boom")
        def close(self):
            self.close_calls += 1
    w = SearchWorker("hello", None, data_source_factory=FixedFactory(PropAttrDS))
    rec = Rec(w)
    if run_worker(w):
        prop_ds = w._factory.instances[0]
        check("get_messages getter AttributeError 走 failed", len(rec.failed) == 1)
        check("属性访问异常未被当作缺失继续", not rec.finished)
        check("属性异常路径数据源已关闭", prop_ds.close_calls == 1)
    safe_cleanup(w)

    # 19. close 抛异常不覆盖原始搜索成功结果（builder 线程内新建实例）
    class CloseRaiseDS(RecDS):
        def close(self):
            raise OSError("close boom")
    fac19 = FixedFactory(lambda: CloseRaiseDS(
        {"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}}, None))
    w = SearchWorker("hello", None, data_source_factory=fac19)
    rec = Rec(w)
    if run_worker(w):
        check("close 失败仍按搜索成功报告", rec.finished and rec.finished[0]["matched"] == 1)
        check("close 失败不产生整体 failed", not rec.failed)
        check("close 异常已被内部记录", len(w.cleanup_errors()) >= 1 or any("清理" in m for m in rec.logs))
    safe_cleanup(w)

    # 20. close 存在但不可调用：记录清理契约异常，不覆盖成功（builder 线程内新建）
    class NonCallableCloseDS(RecDS):
        close = 5
    fac20 = FixedFactory(lambda: NonCallableCloseDS(
        {"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}}, None))
    w = SearchWorker("hello", None, data_source_factory=fac20)
    rec = Rec(w)
    if run_worker(w):
        check("不可调用 close 不覆盖成功", rec.finished and rec.finished[0]["matched"] == 1)
        check("不可调用 close 记录清理异常", len(w.cleanup_errors()) >= 1 or any("清理" in m for m in rec.logs))
    safe_cleanup(w)

    # 21. 动态 __getattr__ 提供基础接口：静态未找到仍可正常读取并搜索成功
    class DynamicDS:
        def __init__(self, chats):
            self._chats = chats
            self.close_calls = 0
        def list_message_chats(self):
            return [{"username": u, "name": v.get("name") or u} for u, v in self._chats.items()]
        def _get_messages(self, user, limit=1000, offset=0):
            c = self._chats.get(user)
            return c["msgs"][offset:offset + limit] if c else []
        def close(self):
            self.close_calls += 1
        def __getattr__(self, name):
            if name == "get_messages":
                return self._get_messages
            raise AttributeError(name)
    dyn_chats = {"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}}
    w = SearchWorker("hello", None, data_source_factory=FixedFactory(lambda: DynamicDS(dyn_chats)))
    rec = Rec(w)
    if run_worker(w):
        dyn = w._factory.instances[0]
        check("动态 __getattr__ 接口可调用并搜索成功", rec.finished and rec.finished[0]["matched"] == 1)
        check("动态接口数据源已关闭", dyn.close_calls == 1)
    safe_cleanup(w)

    print("\n结果: %d passed, %d failed" % (passed, failed))
    return failed


if __name__ == "__main__":
    sys.exit(main())
