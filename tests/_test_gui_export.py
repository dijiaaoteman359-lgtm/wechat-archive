# -*- coding: utf-8 -*-
"""导出页面测试。"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from gui.pages.export_page import ExportPage


def main():
    app = QApplication.instance() or QApplication([])
    passed = 0
    failed = 0

    def check(name, cond):
        nonlocal passed, failed
        if cond:
            print(f"  OK  {name}")
            passed += 1
        else:
            print(f"  FAIL {name}")
            failed += 1

    def wait_for(page, text, timeout=50):
        for _ in range(timeout):
            app.processEvents()
            if text in page.stats_label.text():
                return True
            time.sleep(0.1)
        return False

    # 基础
    page = ExportPage()
    check("页面创建", page is not None)
    check("6个会话", page.chat_list.count() == 6)

    page.search_edit.setText("群")
    check("搜索过滤", page.chat_list.count() == 2)
    page.search_edit.setText("")

    page.chat_list.item(0).setCheckState(Qt.Checked)
    check("勾选", page.chat_list.item(0).checkState() == Qt.Checked)
    check("计数更新", "1 / 6" in page.count_label.text())

    page.select_all_btn.click()
    check("全选", len(page._selected_chats()) == 6)
    page.clear_btn.click()
    check("取消全选", len(page._selected_chats()) == 0)

    page.search_edit.setText("群")
    check("搜索过滤2", page.chat_list.count() == 2)
    page.select_all_btn.click()
    check("搜索内全选2个", len(page._selected_chats()) == 2)
    page.search_edit.setText("")
    check("过滤清除后保留选择", len(page._selected_chats()) == 2)
    page.clear_btn.click()
    check("清除", len(page._selected_chats()) == 0)
    page.chat_list.item(0).setCheckState(Qt.Checked)

    page.fmt_checks["html"].setChecked(True)
    check("格式", "html" in page._selected_formats())

    out_dir = os.path.join(os.environ.get("TEMP", "."), "gui_test_out")
    os.makedirs(out_dir, exist_ok=True)
    page.out_dir_edit.setText(out_dir)

    page._start()
    check("任务启动", page._worker is not None and page._worker.isRunning())
    check("完成", wait_for(page, "完成"))

    # request_close 空闲返回 True
    check("空闲关闭", page.request_close())

    # 运行中关闭
    page2 = ExportPage()
    for i in range(page2.chat_list.count()):
        page2.chat_list.item(i).setCheckState(Qt.Checked)
    page2.fmt_checks["txt"].setChecked(True)
    page2.out_dir_edit.setText(out_dir)
    page2._start()
    time.sleep(0.2)
    check("运行中", page2._worker.isRunning())
    check("首次关闭被忽略", not page2.request_close())
    # 等待线程结束，自动再次关闭
    for _ in range(50):
        app.processEvents()
        if page2._worker is None:
            break
        time.sleep(0.1)
    check("线程结束后 worker 清理", page2._worker is None)

    # 日期校验
    page3 = ExportPage()
    page3.chat_list.item(0).setCheckState(Qt.Checked)
    page3.fmt_checks["txt"].setChecked(True)
    page3.out_dir_edit.setText(out_dir)
    from PySide6.QtCore import QDate
    page3.start_date.setDate(QDate(2025, 12, 31))
    page3.end_date.setDate(QDate(2025, 1, 1))
    page3._start()
    check("开始晚于结束阻止", "开始日期" in page3.stats_label.text())

    page3.start_date.setDate(QDate(2025, 1, 1))
    page3.end_date.setDate(QDate(2025, 1, 1))
    page3._start()
    check("日期相同允许", page3._worker is not None)
    check("page3 完成", wait_for(page3, "完成"))
    for _ in range(30):
        app.processEvents()
        if page3._worker is None:
            break
        time.sleep(0.1)
    check("page3 清理", page3._worker is None)

    # 目录不存在
    page4 = ExportPage()
    page4.chat_list.item(0).setCheckState(Qt.Checked)
    page4.fmt_checks["txt"].setChecked(True)
    page4.out_dir_edit.setText("Z:/nonexistent_xyz")
    page4._start()
    check("目录不存在阻止", "不存在" in page4.stats_label.text())

    # 连续两个任务
    page5 = ExportPage()
    page5.chat_list.item(0).setCheckState(Qt.Checked)
    page5.fmt_checks["txt"].setChecked(True)
    page5.out_dir_edit.setText(out_dir)
    page5._start()
    old = page5._worker
    check("page5 第一次完成", wait_for(page5, "完成"))
    # 等第一次任务清理完成
    for _ in range(30):
        app.processEvents()
        if page5._worker is None:
            break
        time.sleep(0.1)
    check("page5 第一次清理", page5._worker is None)
    page5.chat_list.item(1).setCheckState(Qt.Checked)
    page5._start()
    check("第二个任务新 worker", page5._worker is not None and page5._worker is not old)
    # 确认第二次任务已启动，且不是第一次的旧状态
    app.processEvents()
    check("第二次任务运行中", page5._worker.isRunning())
    check("page5 第二次完成", wait_for(page5, "完成"))
    # 等第二次任务清理完成
    for _ in range(30):
        app.processEvents()
        if page5._worker is None:
            break
        time.sleep(0.1)
    check("page5 第二次清理", page5._worker is None)

    # 取消后重新启动
    page6 = ExportPage()
    for i in range(page6.chat_list.count()):
        page6.chat_list.item(i).setCheckState(Qt.Checked)
    page6.fmt_checks["txt"].setChecked(True)
    page6.out_dir_edit.setText(out_dir)
    page6._start()
    old6 = page6._worker
    time.sleep(0.2)
    page6._cancel()
    check("page6 取消", wait_for(page6, "取消"))
    # 等旧 Worker 清理完成
    for _ in range(30):
        app.processEvents()
        if page6._worker is None:
            break
        time.sleep(0.1)
    check("page6 取消后 worker 清理", page6._worker is None)
    page6._start()
    check("取消后创建新 worker", page6._worker is not None and page6._worker is not old6)
    check("新 worker 运行中", page6._worker is not None and page6._worker.isRunning())
    check("page6 完成", wait_for(page6, "完成"))
    for _ in range(30):
        app.processEvents()
        if page6._worker is None:
            break
        time.sleep(0.1)
    check("page6 重启后清理", page6._worker is None)

    # 失败后重启（真实触发父类 run() 的 except 分支）
    from gui.workers.export_worker import ExportWorker

    page7 = ExportPage()
    page7.chat_list.item(0).setCheckState(Qt.Checked)
    page7.fmt_checks["txt"].setChecked(True)
    page7.out_dir_edit.setText(out_dir)
    # 传入不可解包的 chats，让父类 run() 内的 for 循环抛异常
    page7._cleanup_pending = True
    page7.start_btn.setEnabled(False)
    page7.cancel_btn.setEnabled(True)
    page7._worker = ExportWorker([123], ["txt"], out_dir)  # 不是 (name, count)
    page7._worker.progress.connect(page7._on_progress)
    page7._worker.log.connect(page7._on_log)
    page7._worker.finished_ok.connect(page7._on_done)
    page7._worker.failed.connect(page7._on_failed)
    page7._worker.cancelled.connect(page7._on_cancelled)
    page7._worker.finished.connect(page7._on_thread_finished)
    page7._worker.start()
    assert wait_for(page7, "失败"), "失败信号未触发"
    check("失败提示", "失败" in page7.stats_label.text())
    check("失败后开始按钮恢复", page7.start_btn.isEnabled())
    check("失败后取消按钮禁用", not page7.cancel_btn.isEnabled())
    for _ in range(30):
        app.processEvents()
        if page7._worker is None:
            break
        time.sleep(0.1)
    check("失败后 worker 清理", page7._worker is None)
    check("失败后 cleanup 清除", not page7._cleanup_pending)
    page7._start()
    check("失败后可重启", page7._worker is not None)
    check("page7 重启完成", wait_for(page7, "完成"))
    for _ in range(30):
        app.processEvents()
        if page7._worker is None:
            break
        time.sleep(0.1)
    check("page7 重启后清理", page7._worker is None)

    # 清理窗口：cleanup_pending 时 request_close 返回 False
    page7b = ExportPage()
    page7b._cleanup_pending = True
    page7b._worker = None  # 线程已停但槽未执行
    check("清理中关闭被忽略", not page7b.request_close())
    # 模拟槽执行
    page7b._on_thread_finished()
    check("清理后可关闭", page7b.request_close())

    # 长时间任务关闭（>5s）
    class SlowWorker(ExportWorker):
        def run(self):
            time.sleep(6)  # 实际 6 秒
            self.finished_ok.emit({"done": 1, "skipped": 0})

    page8 = ExportPage()
    page8.chat_list.item(0).setCheckState(Qt.Checked)
    page8.fmt_checks["txt"].setChecked(True)
    page8.out_dir_edit.setText(out_dir)
    page8._cleanup_pending = True
    page8.start_btn.setEnabled(False)
    page8.cancel_btn.setEnabled(True)
    page8._worker = SlowWorker([("长任务", 1)], ["txt"], out_dir)
    page8._worker.progress.connect(page8._on_progress)
    page8._worker.log.connect(page8._on_log)
    page8._worker.finished_ok.connect(page8._on_done)
    page8._worker.failed.connect(page8._on_failed)
    page8._worker.cancelled.connect(page8._on_cancelled)
    page8._worker.finished.connect(page8._on_thread_finished)
    page8._worker.start()
    time.sleep(0.5)
    check("长时间任务运行中", page8._worker.isRunning())
    check("关闭被忽略", not page8.request_close())
    t0 = time.time()
    for _ in range(120):
        app.processEvents()
        if page8._worker is None:
            break
        time.sleep(0.1)
    elapsed = time.time() - t0
    check("长时间任务结束后 worker 清理", page8._worker is None)
    print(f"  (长任务实测等待 {elapsed:.1f}s)")

    # 清理
    pages = [page, page2, page3, page4, page5, page6, page7, page7b, page8]
    for p in pages:
        p.request_close()
    t0 = time.time()
    while time.time() - t0 < 10:
        app.processEvents()
        if all(p._worker is None for p in pages):
            break
        time.sleep(0.05)
    for _ in range(20):
        app.processEvents()
        time.sleep(0.05)

    print(f"\n结果: {passed} passed, {failed} failed")
    for p in pages:
        p.deleteLater()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.05)
    return failed


if __name__ == "__main__":
    sys.exit(main())
