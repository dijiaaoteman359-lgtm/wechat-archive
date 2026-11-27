# -*- coding: utf-8 -*-
"""搜索页面测试（E3 迁移：工厂注入，Fake 内存数据源，真实 QThread）。"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"
import sys, time, threading, datetime as _dt
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QDate
from gui.pages.search_page import SearchPage


def ts(y, m, d):
    return int(_dt.datetime(y, m, d).timestamp())


def msg(local_id, content, t, sender="张三", mtype="text"):
    return {"local_id": local_id, "shard": "s.db", "type": mtype,
            "content": content, "sender_username": sender, "create_time": t}


CHATS = {
    "u1": {"name": "张三", "msgs": [msg(1, "明天开会", ts(2025, 10, 31)),
                                   msg(2, "收到明天见", ts(2025, 11, 2))]},
    "u2": {"name": "李四", "msgs": [msg(3, "会议纪要", ts(2025, 11, 1))]},
    "u3": {"name": "王五", "msgs": [msg(4, "游戏开黑", ts(2025, 11, 4))]},
}


class PageDS:
    def __init__(self, chats, factory):
        self._chats = chats
        self.per_user = {}
        self.msg_calls = 0

    def list_message_chats(self):
        return [{"username": u, "name": v.get("name") or u}
                for u, v in self._chats.items()]

    def get_messages(self, user, limit=1000, offset=0):
        self.msg_calls += 1
        self.per_user[user] = self.per_user.get(user, 0) + 1
        c = self._chats.get(user)
        return c["msgs"][offset:offset + limit] if c else []

    def close(self):
        pass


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


def main():
    app = QApplication.instance() or QApplication([])
    passed = failed = 0
    def check(name, cond):
        nonlocal passed, failed
        if cond: print(f"  OK  {name}"); passed += 1
        else: print(f"  FAIL {name}"); failed += 1

    def wait_loader(page, timeout=30):
        for _ in range(timeout):
            app.processEvents()
            state_ok = page._state in ("READY", "READY_WITH_ANOMALIES", "EMPTY_CHATS",
                                       "LOAD_FAILED", "CONFIG_ERROR")
            if state_ok and (page._state == "CONFIG_ERROR" or page._loader is None):
                return True
            time.sleep(0.1)
        return False

    def wait_for(page, text, timeout=30):
        for _ in range(timeout):
            app.processEvents()
            if text in page.stats_label.text(): return True
            time.sleep(0.1)
        return False

    def wait_clean(page):
        for _ in range(30):
            app.processEvents()
            if page._worker is None: return True
            time.sleep(0.1)
        return page._worker is None

    # 页面创建（工厂注入）
    fac = PageFactory(CHATS)
    p = SearchPage(data_source_factory=fac)
    check("页面创建", p is not None)
    check("Loader 完成", wait_loader(p))

    # 空关键词
    p._start()
    check("空关键词阻止", "关键词" in p.stats_label.text())

    # 日期反序
    p.kw_edit.setText("测试")
    p.start_date.setDate(QDate(2025, 12, 31))
    p.end_date.setDate(QDate(2025, 1, 1))
    p._start()
    check("日期反序阻止", "开始日期" in p.stats_label.text())

    # 正常搜索（全部会话）
    p.start_date.setDate(QDate(2020, 1, 1))
    p.end_date.setDate(QDate(2030, 1, 1))
    p.kw_edit.setText("明天")
    p.chat_combo.setCurrentIndex(0)
    p._start()
    check("Worker 已创建", p._worker is not None)
    check("全部会话 chats=None", p._worker.chats is None)
    check("搜索完成", wait_for(p, "命中"))
    check("清理", wait_clean(p))
    check("有结果", p.table.rowCount() >= 1)
    chats_found = set(p.table.item(i, 0).text() for i in range(p.table.rowCount()))
    check("多会话结果", len(chats_found) >= 1)

    # 指定会话（按 username 选中 u1）
    p2 = SearchPage(data_source_factory=PageFactory(CHATS))
    wait_loader(p2)
    p2.start_date.setDate(QDate(2020, 1, 1)); p2.end_date.setDate(QDate(2030, 1, 1))
    p2.kw_edit.setText("明天")
    idx = p2.chat_combo.findData("u1")
    p2.chat_combo.setCurrentIndex(idx)
    p2._start()
    check("指定会话传 {username,name}",
          p2._worker.chats == [{"username": "u1", "name": "张三"}])
    wait_for(p2, "命中")
    wait_clean(p2)
    check("指定会话结果", p2.table.rowCount() >= 1)
    chats2 = set(p2.table.item(i, 0).text() for i in range(p2.table.rowCount()))
    check("结果全是张三", chats2 == {"张三"})

    # 日期过滤：范围只覆盖 2025-11-01，当天有“会议纪要”
    p3 = SearchPage(data_source_factory=PageFactory(CHATS))
    wait_loader(p3)
    p3.start_date.setDate(QDate(2025, 11, 1)); p3.end_date.setDate(QDate(2025, 11, 1))
    p3.kw_edit.setText("会议")
    p3.chat_combo.setCurrentIndex(0)
    p3._start()
    wait_for(p3, "命中")
    wait_clean(p3)
    check("日期过滤命中1条", p3.table.rowCount() == 1)

    # 日期过滤：范围无结果
    p4 = SearchPage(data_source_factory=PageFactory(CHATS))
    wait_loader(p4)
    p4.start_date.setDate(QDate(2020, 1, 1)); p4.end_date.setDate(QDate(2020, 12, 31))
    p4.kw_edit.setText("开会")
    p4._start()
    wait_for(p4, "命中 0")
    wait_clean(p4)
    check("无结果", p4.table.rowCount() == 0)
    check("无结果导出禁用", not p4.export_btn.isEnabled())

    # 默认日期直接搜索
    p0 = SearchPage(data_source_factory=PageFactory(CHATS))
    wait_loader(p0)
    p0.kw_edit.setText("明天")
    p0.chat_combo.setCurrentIndex(0)
    p0._start()
    wait_for(p0, "命中")
    wait_clean(p0)
    check("默认日期能搜到", p0.table.rowCount() >= 1)

    # 导出关键词一致性（检查实际参数）
    import search as search_mod
    p.kw_edit.setText("明天")
    p._start()
    wait_for(p, "命中")
    wait_clean(p)
    captured = {}
    orig = search_mod.render_search_html
    def fake(result, keyword, out_path):
        captured["keyword"] = keyword
        captured["scanned"] = result["scanned"]
        return out_path
    search_mod.render_search_html = fake
    try:
        p.kw_edit.setText("其他关键词")
        p._export()
    finally:
        search_mod.render_search_html = orig
    check("导出关键词仍是明天", captured.get("keyword") == "明天")
    check("导出scanned是真实扫描数", captured.get("scanned") == p._last_stats["scanned"])

    # 取消（阻塞式数据源）
    entered = threading.Event()
    release = threading.Event()
    fac5 = BlockingFactory(CHATS, entered, release, "u1")
    p5 = SearchPage(data_source_factory=fac5)
    wait_loader(p5)
    p5.start_date.setDate(QDate(2020, 1, 1)); p5.end_date.setDate(QDate(2030, 1, 1))
    p5.kw_edit.setText("开会")
    p5._start()
    entered_ok = entered.wait(3.0)
    check("取消场景已进入阻塞位置", entered_ok)
    try:
        if entered_ok:
            p5._cancel()
    finally:
        release.set()
    check("取消", wait_for(p5, "取消"))
    wait_clean(p5)

    # 导出
    p._export()
    check("导出完成", "导出" in p.stats_label.text())

    check("空闲关闭", p.request_close())

    print(f"\n结果: {passed} passed, {failed} failed")
    return failed


if __name__ == "__main__":
    sys.exit(main())
