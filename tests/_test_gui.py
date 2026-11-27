# -*- coding: utf-8 -*-
"""GUI 基础测试"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"
import sys
import tempfile
import shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings

from gui.main_window import MainWindow
from gui.pages.settings_page import APP_ORG, APP_NAME


def test_main_window():
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    assert win.windowTitle() == "微信聊天记录管理助手"
    assert win.stack.count() == 6
    print("OK 1 主窗口创建")


def test_home_page():
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    win._switch("home")
    assert win.stack.currentWidget() == win.home
    print("OK 2 首页显示")


def test_nav_switch():
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    for key in ["export", "search", "files", "settings", "about"]:
        win._switch(key)
        assert win.stack.currentWidget() == win.pages[key]
    print("OK 3 导航切换")


def test_settings_save():
    app = QApplication.instance() or QApplication([])
    QSettings(APP_ORG, APP_NAME).clear()
    out_dir = tempfile.mkdtemp(prefix="gui_test_settings_")
    win = MainWindow()
    s = win.settings
    s.out_dir_edit.setText(out_dir)
    s._save()
    QSettings(APP_ORG, APP_NAME).sync()

    win2 = MainWindow()
    assert win2.settings.out_dir_edit.text() == out_dir
    QSettings(APP_ORG, APP_NAME).clear()
    shutil.rmtree(out_dir, ignore_errors=True)
    print("OK 4 设置持久化")


if __name__ == "__main__":
    test_main_window()
    test_home_page()
    test_nav_switch()
    test_settings_save()
    print("\n全部 GUI 测试通过")
