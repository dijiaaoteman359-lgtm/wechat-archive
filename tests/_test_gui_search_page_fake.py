# -*- coding: utf-8 -*-
"""SearchPage 工厂注入独立测试（E3 迁移）。真实 QApplication + 真实 QThread.start()。

会话列表由 E2 ChatListLoader 异步加载；搜索数据源由 SearchWorker 在后台线程内
通过工厂创建。不使用直接 db 注入，不依赖演示数据。
"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"
import sys, time, threading, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QDate
from gui.pages.search_page import SearchPage


def msg(local_id, content, ts, sender="张三", mtype="text"):
    return {"local_id": local_id, "shard": "s.db", "type": mtype,
            "content": content, "sender_username": sender, "create_time": ts}


class PageDS:
    """记录调用与会话的内存数据源；每次工厂 create 独立实例。"""
    def __init__(self, chats, factory):
        self._chats = chats
        self._factory = factory
        self.per_user = {}
        self.msg_calls = 0
        self.close_calls = 0

    def list_message_chats(self):
        return [{"username": u, "name": v.get("name") or u}
                for u, v in self._chats.items()]

    def get_messages(self, user, limit=1000, offset=0):
        self.msg_calls += 1
        self.per_user[user] = self.per_user.get(user, 0) + 1
        c = self._chats.get(user)
        if c is None:
            raise OSError("unknown user")
        if c.get("fail_all"):
            raise OSError("read fail")
        return c["msgs"][offset:offset + limit]

    def close(self):
        self.close_calls += 1


class PageFactory:
    def __init__(self, chats):
        self._chats = chats
        self.instances = []

    def create(self):
        ds = PageDS(self._chats, self)
        self.instances.append(ds)
        return ds


class BlockingDS(PageDS):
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


class BlockingFactory(PageFactory):
    def __init__(self, chats, entered, release, block_user):
        super().__init__(chats)
        self._entered = entered
        self._release = release
        self._block_user = block_user

    def create(self):
        ds = BlockingDS(self._chats, self, self._entered,
                        self._release, self._block_user)
        self.instances.append(ds)
        return ds


base = int(datetime.datetime(2026, 1, 1).timestamp())
app = QApplication.instance() or QApplication([])

passed = failed = 0
def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1; print("  OK  %s" % name)
    else:
        failed += 1; print("  FAIL %s  %s" % (name, detail))


def wide_dates(page):
    page.start_date.setDate(QDate(2020, 1, 1))
    page.end_date.setDate(QDate(2030, 1, 1))


def wait_loader(page, timeout=30):
    """Loader 收尾等待：进入终态；启动过 Loader 的页面还须 Loader 引用为 None。"""
    for _ in range(timeout):
        app.processEvents()
        state_ok = page._state in ("READY", "READY_WITH_ANOMALIES", "EMPTY_CHATS",
                                   "LOAD_FAILED", "CONFIG_ERROR")
        if state_ok and (page._state == "CONFIG_ERROR" or page._loader is None):
            return True
        time.sleep(0.1)
    app.processEvents()
    return False


def wait_label(page, text, timeout=30):
    for _ in range(timeout):
        app.processEvents()
        if text in page.stats_label.text():
            return True
        time.sleep(0.1)
    app.processEvents()
    return False


def wait_clean(page, timeout=30):
    for _ in range(timeout):
        app.processEvents()
        if page._worker is None:
            return True
        time.sleep(0.1)
    app.processEvents()
    running = page._worker is not None and page._worker.isRunning()
    check("Worker 引用已清理", page._worker is None,
          "残留 worker, running=%s" % running)
    return page._worker is None


def finish_blocking(page, release, label, timeout=3000):
    release.set()
    w = page._worker
    if w is not None and w.isRunning():
        ended = w.wait(timeout)
        app.processEvents()
        if not ended or not w.isFinished():
            check("%s 线程在超时内结束" % label, False,
                  "wait=%s isRunning=%s，未销毁" % (ended, w.isRunning()))
            return False
    app.processEvents()
    check("%s 线程已结束并清理" % label, page._worker is None)
    return page._worker is None


def safe_teardown(page, timeout=3000):
    w = page._worker
    if w is not None and w.isRunning():
        w.cancel()
        if not w.wait(timeout):
            check("收尾线程在超时内结束", False, "仍在运行，未销毁")
            return False
    app.processEvents()
    return True


def main():
    # 1. 页面接收注入工厂；下拉由异步 Loader 填充；页面不保存 _db
    fac1 = PageFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    p = SearchPage(data_source_factory=fac1)
    check("工厂注入页面", p._factory is fac1)
    check("页面不保存 _db", not hasattr(p, "_db"))
    check("Loader 完成", wait_loader(p))
    check("下拉按 Loader 会话填充", p.chat_combo.itemText(1) == "张三")
    safe_teardown(p)

    # 2. 工厂缺失：进入 CONFIG_ERROR，不建 Worker、不用演示数据
    p0 = SearchPage(data_source_factory=None)
    check("无工厂进入配置错误", p0._state == "CONFIG_ERROR")
    check("配置错误未创建 Worker", p0._worker is None)
    check("配置错误下拉仅全部会话", p0.chat_combo.count() == 1)
    check("页面不保存 _db", not hasattr(p0, "_db"))
    safe_teardown(p0)

    # 3. 输入关键词后创建并启动 Worker，Worker 由工厂注入
    fac3 = PageFactory({"u1": {"name": "张三", "msgs": [msg(1, "开会 hello", base)]}})
    p3 = SearchPage(data_source_factory=fac3)
    wait_loader(p3)
    wide_dates(p3)
    p3.kw_edit.setText("hello")
    p3.chat_combo.setCurrentIndex(0)
    p3._start()
    check("已创建 Worker", p3._worker is not None)
    check("Worker 持有工厂", p3._worker._factory is fac3)
    wait_clean(p3)

    # 4. 正常搜索展示结果
    check("正常完成显示命中", wait_label(p3, "命中"))
    check("结果行数正确", p3.table.rowCount() == 1)
    check("完成后 Worker 引用清理", p3._worker is None)

    # 5. 无匹配：空结果，不误判异常
    fac5 = PageFactory({"u1": {"name": "张三", "msgs": [msg(1, "无关", base)]}})
    p5 = SearchPage(data_source_factory=fac5)
    wait_loader(p5)
    wide_dates(p5)
    p5.kw_edit.setText("不存在词")
    p5._start()
    check("无匹配正常完成", wait_label(p5, "命中 0"))
    check("无匹配空结果", p5.table.rowCount() == 0)
    check("无匹配不算失败", "失败" not in p5.stats_label.text())
    wait_clean(p5)

    # 6. 空关键词：明确错误提示，不启动 Worker
    fac6 = PageFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    p6 = SearchPage(data_source_factory=fac6)
    wait_loader(p6)
    wide_dates(p6)
    p6.kw_edit.setText("   ")
    p6._start()
    check("空关键词提示错误", "关键词" in p6.stats_label.text())
    check("空关键词未启动 Worker", p6._worker is None)
    check("空关键词未读取消息", fac6.instances[-1].msg_calls == 0)

    # 7. 指定会话：传 {username,name}，只搜索选中会话
    fac7 = PageFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]},
                        "u2": {"name": "李四", "msgs": [msg(2, "hello", base + 1)]},
                        "u3": {"name": "王五", "msgs": [msg(3, "hello", base + 2)]}})
    p7 = SearchPage(data_source_factory=fac7)
    wait_loader(p7)
    wide_dates(p7)
    p7.kw_edit.setText("hello")
    idx = p7.chat_combo.findData("u2")
    p7.chat_combo.setCurrentIndex(idx)
    p7._start()
    check("指定会话传入 {username,name}",
          p7._worker.chats == [{"username": "u2", "name": "李四"}])
    wait_clean(p7)
    chats_found = {p7.table.item(i, 0).text() for i in range(p7.table.rowCount())}
    check("只命中选中会话", chats_found == {"李四"})
    check("未搜索未选中会话", set(fac7.instances[-1].per_user.keys()) == {"u2"})

    # 8. 全部会话：chats 传 None
    fac8 = PageFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]},
                        "u2": {"name": "李四", "msgs": [msg(2, "hello", base + 1)]}})
    p8 = SearchPage(data_source_factory=fac8)
    wait_loader(p8)
    wide_dates(p8)
    p8.kw_edit.setText("hello")
    p8.chat_combo.setCurrentIndex(0)
    p8._start()
    check("全部会话传 None", p8._worker.chats is None)
    wait_clean(p8)

    # 9. 日期范围正确传递
    fac9 = PageFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    p9 = SearchPage(data_source_factory=fac9)
    wait_loader(p9)
    p9.start_date.setDate(QDate(2025, 3, 1))
    p9.end_date.setDate(QDate(2025, 6, 30))
    p9.kw_edit.setText("hello")
    p9._start()
    check("开始日期传递", p9._worker.date_start == "2025-03-01")
    check("结束日期传递", p9._worker.date_end == "2025-06-30")
    wait_clean(p9)

    # 10. 搜索期间重复点击不产生第二个并发 Worker
    entered10 = threading.Event()
    release10 = threading.Event()
    fac10 = BlockingFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}},
                            entered10, release10, "u1")
    p10 = SearchPage(data_source_factory=fac10)
    wait_loader(p10)
    wide_dates(p10)
    p10.kw_edit.setText("hello")
    p10._start()
    first = p10._worker
    entered_ok10 = entered10.wait(3.0)
    check("重复点击场景已进入阻塞位置", entered_ok10, "Worker 未在超时内进入数据源调用")
    try:
        if entered_ok10:
            p10._start()
            check("重复点击未新建 Worker", p10._worker is first)
            check("仍只有一个活动 Worker", first.isRunning())
    finally:
        finish_blocking(p10, release10, "重复点击场景")

    # 11. 运行期间取消
    entered11 = threading.Event()
    release11 = threading.Event()
    fac11 = BlockingFactory({"u1": {"name": "A", "msgs": [msg(1, "hello", base)]},
                             "u2": {"name": "B", "msgs": [msg(2, "hello", base + 1)]}},
                            entered11, release11, "u1")
    p11 = SearchPage(data_source_factory=fac11)
    wait_loader(p11)
    wide_dates(p11)
    p11.kw_edit.setText("hello")
    p11._start()
    entered_ok11 = entered11.wait(3.0)
    check("取消场景已进入阻塞位置", entered_ok11, "Worker 未在超时内进入数据源调用")
    try:
        if entered_ok11:
            p11._cancel()
    finally:
        finish_blocking(p11, release11, "运行期间取消场景")
    check("取消后显示已取消", "已取消" in p11.stats_label.text())
    check("取消后恢复搜索按钮", p11.search_btn.isEnabled())
    check("取消后禁用取消按钮", not p11.cancel_btn.isEnabled())

    # 12. 部分失败：保留成功结果并明确提示
    fac12 = PageFactory({"u1": {"name": "失败会话", "msgs": [], "fail_all": True},
                         "u2": {"name": "成功会话", "msgs": [msg(2, "hello", base)]}})
    p12 = SearchPage(data_source_factory=fac12)
    wait_loader(p12)
    wide_dates(p12)
    p12.kw_edit.setText("hello")
    p12._start()
    check("部分失败显示提示", wait_label(p12, "失败"))
    wait_clean(p12)
    check("部分失败保留成功结果", p12.table.rowCount() == 1)
    check("部分失败提示含失败会话", "u1" in p12.stats_label.text())

    # 13. get_messages 执行期异常导致部分搜索失败：任务正常完成，进入 SEARCH_PARTIAL，
    #     保留失败会话信息；不判为基础接口缺失，也不误判 SEARCH_FAILED。
    class CallRaiseDS(PageDS):
        def get_messages(self, user, limit=1000, offset=0):
            raise AttributeError("get_messages 执行期异常")
    class CallRaiseFactory(PageFactory):
        def create(self):
            ds = CallRaiseDS(self._chats, self)
            self.instances.append(ds)
            return ds
    fac13 = CallRaiseFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    p13 = SearchPage(data_source_factory=fac13)
    wait_loader(p13)
    wide_dates(p13)
    p13.kw_edit.setText("hello")
    p13._start()
    check("执行期异常按部分失败提示", wait_label(p13, "失败"))
    wait_clean(p13)
    check("任务正常完成进入 SEARCH_PARTIAL", p13._state == "SEARCH_PARTIAL")
    check("统计 partial=True", p13._last_stats.get("partial") is True)
    check("保留失败会话信息", p13._last_stats.get("failed_chats") == ["u1"])
    check("未误判为 SEARCH_FAILED", p13._state != "SEARCH_FAILED")
    check("部分失败后恢复搜索按钮", p13.search_btn.isEnabled())

    # 14. (0,0) 未知进度：处理器不除零、不抛异常
    fac14 = PageFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    p14 = SearchPage(data_source_factory=fac14)
    wait_loader(p14)
    wide_dates(p14)
    p14._on_progress(0, 0)
    check("未知进度进入不确定态", p14.progress.maximum() == 0 and p14.progress.minimum() == 0)
    p14.kw_edit.setText("hello")
    p14._start()
    check("未知进度搜索无异常完成", wait_label(p14, "命中"))
    wait_clean(p14)

    # 15. 已知进度正确更新
    import gui.pages.search_page as sp_mod
    fac15 = PageFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]},
                         "u2": {"name": "李四", "msgs": [msg(2, "hello", base + 1)]}})
    p15 = SearchPage(data_source_factory=fac15)
    wait_loader(p15)
    wide_dates(p15)
    p15.kw_edit.setText("hello")
    p15.chat_combo.setCurrentIndex(p15.chat_combo.findData("u1"))
    prog = []
    orig_worker = sp_mod.SearchWorker
    class ProbeWorker(orig_worker):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.progress.connect(lambda c, t: prog.append((c, t)))
    sp_mod.SearchWorker = ProbeWorker
    try:
        p15._start()
        wait_clean(p15)
    finally:
        sp_mod.SearchWorker = orig_worker
    check("已知进度完成 (1,1)", prog and prog[-1] == (1, 1))

    # 16. 连续多次搜索不冲突
    fac16 = PageFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    p16 = SearchPage(data_source_factory=fac16)
    wait_loader(p16)
    wide_dates(p16)
    for i in range(2):
        p16.kw_edit.setText("hello")
        p16._start()
        check("第 %d 次搜索完成" % (i + 1), wait_label(p16, "命中"))
        wait_clean(p16)
    check("连续搜索后引用已清理", p16._worker is None)

    # 17. 页面关闭时运行中的 Worker 安全退出
    entered17 = threading.Event()
    release17 = threading.Event()
    fac17 = BlockingFactory({"u1": {"name": "A", "msgs": [msg(1, "hello", base)]},
                             "u2": {"name": "B", "msgs": [msg(2, "hello", base + 1)]}},
                            entered17, release17, "u1")
    p17 = SearchPage(data_source_factory=fac17)
    wait_loader(p17)
    wide_dates(p17)
    p17.kw_edit.setText("hello")
    p17._start()
    entered_ok17 = entered17.wait(3.0)
    check("关闭场景已进入阻塞位置", entered_ok17, "Worker 未在超时内进入数据源调用")
    try:
        if entered_ok17:
            check("关闭先拦截", p17.request_close() is False)
    finally:
        finish_blocking(p17, release17, "页面关闭场景")
    check("关闭后无遗留运行 Worker", p17._worker is None)

    # 18. 连续搜索清理旧结果：第二次零命中后内部结果与导出态均复位
    fac18 = PageFactory({"u1": {"name": "张三", "msgs": [msg(1, "hello", base)]}})
    p18 = SearchPage(data_source_factory=fac18)
    wait_loader(p18)
    wide_dates(p18)
    p18.kw_edit.setText("hello")
    p18._start()
    check("首次搜索命中", wait_label(p18, "命中"))
    wait_clean(p18)
    check("首次表格有一行", p18.table.rowCount() == 1)
    check("首次内部结果保留一条", len(p18._results) == 1)
    p18.kw_edit.setText("zzz")
    p18._start()
    check("第二次零命中完成", wait_label(p18, "命中 0"))
    wait_clean(p18)
    check("第二次表格为空", p18.table.rowCount() == 0)
    check("第二次内部结果已清空", p18._results == [])
    check("第二次导出按钮禁用", not p18.export_btn.isEnabled())
    check("第二次统计零命中", p18._last_stats["matched"] == 0)

    print("\n结果: %d passed, %d failed" % (passed, failed))
    return failed


if __name__ == "__main__":
    sys.exit(main())
