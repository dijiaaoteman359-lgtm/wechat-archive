# -*- coding: utf-8 -*-
"""主窗口：左侧导航 + 右侧页面栈 + 全局后台关闭协调。"""
from PySide6.QtWidgets import (QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
                               QPushButton, QStackedWidget, QButtonGroup,
                               QLabel, QFrame)
from PySide6.QtCore import Qt, QTimer

from gui.pages.home_page import HomePage
from gui.pages.settings_page import SettingsPage
from gui.pages.about_page import AboutPage
from gui.pages.files_page import FilesPage
from gui.pages.export_page import ExportPage
from gui.pages.search_page import SearchPage
from gui.data_source import FakeIsolatedDataSourceFactory
from gui.version import VERSION_LABEL

# 关闭等待警告阈值（毫秒）：仅为用户提示阈值，不是强制结束线程的期限。
CLOSE_WAIT_WARNING_MS = 10000


class MainWindow(QMainWindow):
    """主窗口；汇总各页面后台状态统一评估关闭。"""

    def __init__(self, factory=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("微信聊天记录管理助手")
        self.resize(1180, 760)
        self.setMinimumSize(980, 620)

        self._explicit_factory = factory is not None
        self._data_source_factory = (
            factory if factory is not None else FakeIsolatedDataSourceFactory()
        )

        self._close_requested = False
        self._close_approved = False
        self._close_recheck_scheduled = False
        self._warning_timer = QTimer(self)
        self._warning_timer.setSingleShot(True)
        self._warning_timer.timeout.connect(self._show_close_warning)

        central = QWidget()
        central.setObjectName("appRoot")
        self.setCentralWidget(central)
        h = QHBoxLayout(central)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        nav = QWidget()
        nav.setObjectName("navBar")
        nav.setFixedWidth(248)
        nv = QVBoxLayout(nav)
        nv.setContentsMargins(22, 28, 22, 22)
        nv.setSpacing(3)

        brand = QFrame()
        brand.setObjectName("navBrand")
        bh = QHBoxLayout(brand)
        bh.setContentsMargins(2, 0, 2, 10)
        bh.setSpacing(12)
        logo = QLabel("W")
        logo.setObjectName("brandLogo")
        logo.setFixedSize(44, 44)
        logo.setAlignment(Qt.AlignCenter)
        bt = QVBoxLayout()
        bt.setSpacing(2)
        brand_name = QLabel("微信档案")
        brand_name.setObjectName("brandName")
        brand_sub = QLabel("WECHAT ARCHIVE")
        brand_sub.setObjectName("brandSub")
        bt.addWidget(brand_name)
        bt.addWidget(brand_sub)
        bh.addWidget(logo)
        bh.addLayout(bt, 1)
        nv.addWidget(brand)
        nv.addSpacing(18)

        rule = QFrame()
        rule.setObjectName("navRule")
        rule.setFixedHeight(1)
        nv.addWidget(rule)
        nv.addSpacing(16)
        section = QLabel("工作台 / INDEX")
        section.setObjectName("navSection")
        nv.addWidget(section)
        nv.addSpacing(10)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)

        pages = [
            ("首页", "home"),
            ("聊天导出", "export"),
            ("聊天搜索", "search"),
            ("文件管理", "files"),
            ("设置", "settings"),
            ("关于", "about"),
        ]
        self.nav_buttons = []
        for text, key in pages:
            btn = QPushButton(text)
            btn.setObjectName("navButton")
            btn.setCheckable(True)
            btn.setFixedHeight(46)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked, k=key: self._switch(k))
            self.nav_group.addButton(btn)
            nv.addWidget(btn)
            self.nav_buttons.append((key, btn))

        nv.addStretch(1)
        local_tip = QLabel("本地只读 · 数据不离开电脑")
        local_tip.setObjectName("navFootnote")
        local_tip.setWordWrap(True)
        version = QLabel(VERSION_LABEL)
        version.setObjectName("navVersion")
        nv.addWidget(local_tip)
        nv.addWidget(version)

        self.stack = QStackedWidget()
        self.stack.setObjectName("pageStack")

        self.home = HomePage()
        # 测试/无工厂模式保留演示导出路径；真实入口显式注入真实工厂。
        export_factory = (
            self._data_source_factory
            if self._explicit_factory and getattr(self._data_source_factory, "real_source", False)
            else None
        )
        self.export = ExportPage(data_source_factory=export_factory)
        self.search = SearchPage(data_source_factory=self._data_source_factory)
        self.files = FilesPage()
        self.settings = SettingsPage()
        self.about = AboutPage()

        self.pages = {
            "home": self.home,
            "export": self.export,
            "search": self.search,
            "files": self.files,
            "settings": self.settings,
            "about": self.about,
        }
        for w in self.pages.values():
            self.stack.addWidget(w)

        h.addWidget(nav)
        h.addWidget(self.stack, 1)

        self.home.open_export.connect(lambda: self._switch("export"))
        self.home.open_search.connect(lambda: self._switch("search"))
        self.home.open_files.connect(lambda: self._switch("files"))

        self.settings.output_dir_changed.connect(self._on_dir_changed)
        self.settings.wechat_source_changed.connect(self._on_source_changed)

        self.search.background_state_changed.connect(self._on_background_state_changed)
        self.export.background_state_changed.connect(self._on_background_state_changed)

        self.statusBar().showMessage("就绪 · 本地只读模式")
        self._switch("home")
        self.nav_buttons[0][1].setChecked(True)

    @property
    def all_background_done(self):
        return self.export.is_background_idle() and self.search.is_background_idle()

    def _on_dir_changed(self, path):
        self.export.apply_default_dir(path)
        self.files.apply_default_dir(path)

    def _on_source_changed(self):
        if hasattr(self.search, "reload_chats"):
            self.search.reload_chats()
        if hasattr(self.export, "refresh_chats"):
            self.export.refresh_chats()

    def _switch(self, key):
        self.stack.setCurrentWidget(self.pages[key])
        for k, btn in self.nav_buttons:
            if k == key:
                btn.setChecked(True)
        if key == "export" and hasattr(self.export, "ensure_chats_loaded"):
            self.export.ensure_chats_loaded()

    # ---- 全局关闭协调 ----
    def _on_background_state_changed(self):
        if not self._close_requested or self._close_approved:
            return
        if self._close_recheck_scheduled:
            return
        self._close_recheck_scheduled = True
        QTimer.singleShot(0, self._recheck_close)

    def _recheck_close(self):
        self._close_recheck_scheduled = False
        if not self._close_requested or self._close_approved:
            return
        if self.all_background_done:
            self._close_approved = True
            self._warning_timer.stop()
            self.close()

    def _show_close_warning(self):
        if self._close_requested and not self._close_approved and not self.all_background_done:
            self.statusBar().showMessage("后台任务仍在安全收尾，请稍候…")

    def closeEvent(self, event):
        if self._close_approved:
            self._close_approved = False
            event.accept()
            return

        self._close_requested = True
        self.export.request_close()
        self.search.request_close()

        if self.all_background_done:
            self._warning_timer.stop()
            event.accept()
            return

        event.ignore()
        if not self._warning_timer.isActive():
            self._warning_timer.start(CLOSE_WAIT_WARNING_MS)
