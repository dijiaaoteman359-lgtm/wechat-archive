# -*- coding: utf-8 -*-
"""设置页面：导出目录与真实微信数据源。"""
import os
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QFormLayout, QLineEdit,
                               QPushButton, QHBoxLayout, QFileDialog, QLabel,
                               QMessageBox, QFrame)
from PySide6.QtCore import Signal
from gui.config import (
    APP_ORG, APP_NAME, get_output_dir, set_output_dir,
    get_wechat_db_dir, get_wechat_account, set_wechat_settings,
)


class SettingsPage(QWidget):
    output_dir_changed = Signal(str)
    wechat_source_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 34, 40, 30)
        layout.setSpacing(12)

        eyebrow = QLabel("ARCHIVE  /  CONFIG")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("设置")
        title.setObjectName("pageTitle")
        subtitle = QLabel("配置导出位置与真实微信数据源；原始数据库只读，不会修改微信文件。")
        subtitle.setObjectName("pageSubtitle")
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(4)

        export_card = QFrame()
        export_card.setObjectName("settingsCard")
        export_layout = QVBoxLayout(export_card)
        export_layout.setContentsMargins(22, 18, 22, 20)
        export_layout.setSpacing(12)
        export_title = QLabel("导出设置")
        export_title.setObjectName("sectionTitle")
        export_layout.addWidget(export_title)

        form = QFormLayout()
        form.setSpacing(12)
        self.out_dir_edit = QLineEdit()
        self.out_dir_edit.setPlaceholderText("选择默认导出目录")
        browse = QPushButton("浏览")
        browse.setObjectName("secondaryButton")
        browse.clicked.connect(self._browse)
        h = QHBoxLayout()
        h.setSpacing(8)
        h.addWidget(self.out_dir_edit, 1)
        h.addWidget(browse)
        form.addRow("默认导出目录", h)
        export_layout.addLayout(form)
        layout.addWidget(export_card)

        source_card = QFrame()
        source_card.setObjectName("settingsCard")
        source_layout = QVBoxLayout(source_card)
        source_layout.setContentsMargins(22, 18, 22, 20)
        source_layout.setSpacing(12)
        source_title = QLabel("微信数据源")
        source_title.setObjectName("sectionTitle")
        source_layout.addWidget(source_title)

        source_form = QFormLayout()
        source_form.setSpacing(12)
        self.db_dir_edit = QLineEdit()
        self.db_dir_edit.setPlaceholderText("留空自动检测，例如 D:\\微信\\聊天记录\\xwechat_files")
        db_browse = QPushButton("选择")
        db_browse.setObjectName("secondaryButton")
        db_browse.clicked.connect(self._browse_db)
        h2 = QHBoxLayout()
        h2.setSpacing(8)
        h2.addWidget(self.db_dir_edit, 1)
        h2.addWidget(db_browse)
        source_form.addRow("数据目录", h2)

        self.account_edit = QLineEdit()
        self.account_edit.setPlaceholderText("留空自动选择最近账号")
        source_form.addRow("账号目录名", self.account_edit)

        detect_row = QHBoxLayout()
        detect = QPushButton("自动检测")
        detect.setObjectName("secondaryButton")
        detect.clicked.connect(self._detect_wechat)
        self.source_status = QLabel("保存后对新加载任务生效")
        self.source_status.setObjectName("muted")
        detect_row.addWidget(detect)
        detect_row.addWidget(self.source_status, 1)
        source_form.addRow("", detect_row)
        source_layout.addLayout(source_form)
        layout.addWidget(source_card)

        actions = QHBoxLayout()
        actions.addStretch()
        save = QPushButton("保存设置")
        save.setObjectName("primaryButton")
        save.clicked.connect(self._save)
        actions.addWidget(save)
        layout.addLayout(actions)
        layout.addStretch()

        self._load()

    def _load(self):
        d = get_output_dir()
        if d:
            self.out_dir_edit.setText(d)
        self.db_dir_edit.setText(get_wechat_db_dir())
        self.account_edit.setText(get_wechat_account())

    def _browse(self):
        current = self.out_dir_edit.text() or os.path.expanduser("~")
        d = QFileDialog.getExistingDirectory(self, "选择导出目录", current)
        if d:
            self.out_dir_edit.setText(d)

    def _browse_db(self):
        current = self.db_dir_edit.text() or os.path.expanduser("~")
        d = QFileDialog.getExistingDirectory(self, "选择微信数据目录", current)
        if d:
            self.db_dir_edit.setText(d)

    def _detect_wechat(self):
        try:
            from wechatauto.db import auto_detect_db_dir, list_accounts
            db_dir = auto_detect_db_dir()
            if not db_dir:
                self.source_status.setText("未检测到微信数据目录")
                return
            self.db_dir_edit.setText(db_dir)
            accounts = list_accounts(db_dir)
            if accounts:
                self.source_status.setText("检测到 %d 个账号，默认自动选择最近账号" % len(accounts))
            else:
                self.source_status.setText("已检测到数据目录，账号目录待连接时确认")
        except Exception as e:
            self.source_status.setText("检测失败: %s" % e)

    def _save(self):
        path = self.out_dir_edit.text().strip()
        ok, reason = set_output_dir(path)
        if not ok:
            if not os.environ.get("GUI_TEST_MODE"):
                QMessageBox.warning(self, "保存失败", reason)
            return

        source_ok, source_reason = set_wechat_settings(
            self.db_dir_edit.text(), self.account_edit.text())
        if not source_ok:
            if not os.environ.get("GUI_TEST_MODE"):
                QMessageBox.warning(self, "数据源保存失败", source_reason)
            return

        self.output_dir_changed.emit(path)
        self.wechat_source_changed.emit()
        self.source_status.setText("设置已保存；新任务将按最新数据源加载")
        if not os.environ.get("GUI_TEST_MODE"):
            QMessageBox.information(self, "提示", "设置已保存。")
