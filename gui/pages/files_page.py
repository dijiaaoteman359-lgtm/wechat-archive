# -*- coding: utf-8 -*-
"""文件管理页面。"""
import os
import subprocess
import datetime as _dt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QMessageBox, QFileDialog,
    QFrame,
)
from PySide6.QtCore import Qt
from gui.config import get_output_dir


class FilesPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._build()
        self._load_from_settings()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 34, 40, 30)
        layout.setSpacing(10)

        eyebrow = QLabel("ARCHIVE  /  STORAGE")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("文件管理")
        title.setObjectName("pageTitle")
        subtitle = QLabel("浏览导出目录，打开或清理归档文件；删除前会再次核对路径边界。")
        subtitle.setObjectName("pageSubtitle")
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(4)

        card = QFrame()
        card.setObjectName("panel")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.path_edit = QLineEdit()
        self.path_edit.setReadOnly(True)
        self.path_edit.setPlaceholderText("导出目录")
        browse = QPushButton("浏览")
        browse.setObjectName("secondaryButton")
        browse.clicked.connect(self._browse)
        refresh = QPushButton("刷新")
        refresh.setObjectName("secondaryButton")
        refresh.clicked.connect(self._load_list)
        bar.addWidget(self.path_edit, 1)
        bar.addWidget(browse)
        bar.addWidget(refresh)
        card_layout.addLayout(bar)

        self.table = QTableWidget(0, 4)
        self.table.setObjectName("fileTable")
        self.table.setHorizontalHeaderLabels(["名称", "类型", "大小", "修改时间"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.doubleClicked.connect(self._open_selected)
        card_layout.addWidget(self.table, 1)

        btn = QHBoxLayout()
        btn.setSpacing(8)
        self.open_btn = QPushButton("打开文件")
        self.open_btn.setObjectName("primaryButton")
        self.open_btn.clicked.connect(self._open_selected)
        self.open_dir_btn = QPushButton("打开所在目录")
        self.open_dir_btn.setObjectName("secondaryButton")
        self.open_dir_btn.clicked.connect(self._open_containing_folder)
        self.del_btn = QPushButton("删除文件")
        self.del_btn.setObjectName("dangerButton")
        self.del_btn.clicked.connect(self._delete_selected)
        btn.addWidget(self.open_btn)
        btn.addWidget(self.open_dir_btn)
        btn.addStretch()
        btn.addWidget(self.del_btn)
        card_layout.addLayout(btn)

        self.status = QLabel("就绪")
        self.status.setObjectName("muted")
        card_layout.addWidget(self.status)
        layout.addWidget(card, 1)

    def _load_from_settings(self):
        d = get_output_dir()
        if d:
            self.path_edit.setText(d)
        self._load_list()

    def apply_default_dir(self, path: str):
        self.path_edit.setText(path)
        self._load_list()

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "选择导出目录", self.path_edit.text() or "")
        if d:
            self.path_edit.setText(d)
            self._load_list()

    def _current_root(self):
        return self.path_edit.text().strip()

    def _load_list(self):
        root = self._current_root()
        self.table.setRowCount(0)
        if not root:
            self.status.setText("未设置导出目录")
            return
        if not os.path.isdir(root):
            self.status.setText(f"目录不存在: {root}")
            return
        try:
            entries = list(os.scandir(root))
        except OSError as e:
            self.status.setText(f"无法访问目录: {e}")
            return
        rows = []
        skipped = 0
        for e in entries:
            try:
                name = e.name
                if getattr(e, "is_symlink", lambda: False)():
                    rows.append((name, "符号链接", "", ""))
                elif e.is_dir(follow_symlinks=False):
                    rows.append((name, "文件夹", "", ""))
                else:
                    st = e.stat()
                    rows.append((name, "文件",
                                 f"{st.st_size / 1024:.1f} KB",
                                 _dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")))
            except OSError:
                skipped += 1
                continue
        self.table.setRowCount(len(rows))
        for i, (name, ftype, size, mtime) in enumerate(rows):
            self.table.setItem(i, 0, QTableWidgetItem(name))
            self.table.setItem(i, 1, QTableWidgetItem(ftype))
            self.table.setItem(i, 2, QTableWidgetItem(size))
            self.table.setItem(i, 3, QTableWidgetItem(mtime))
        msg = f"共 {len(rows)} 项"
        if skipped:
            msg += f"，跳过 {skipped} 项"
        self.status.setText(msg)

    def _selected_path(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        name = self.table.item(row, 0).text()
        return os.path.join(self._current_root(), name)

    def _is_within_root(self, path):
        root = self._current_root()
        if not root:
            return False
        root_abs = os.path.normcase(os.path.realpath(os.path.normpath(os.path.abspath(root))))
        target_abs = os.path.normcase(os.path.realpath(os.path.normpath(os.path.abspath(path))))
        try:
            common = os.path.commonpath([root_abs, target_abs])
        except ValueError:
            return False
        if common != root_abs:
            return False
        if target_abs == root_abs:
            return False
        return True

    def _open_selected(self):
        path = self._selected_path()
        if not path:
            return
        if not self._is_within_root(path):
            self.status.setText("无法打开: 路径越界")
            return
        if os.path.islink(path) or not os.path.isfile(path):
            self.status.setText("无法打开: 不是普通文件")
            return
        try:
            os.startfile(path)
        except OSError as e:
            self.status.setText(f"打开失败: {e}")

    def _open_containing_folder(self):
        path = self._selected_path()
        if not path:
            return
        if not self._is_within_root(path):
            self.status.setText("路径越界")
            return
        if not os.path.isfile(path) or os.path.islink(path):
            self.status.setText("文件不存在或不是普通文件")
            return
        try:
            subprocess.Popen(["explorer", "/select,", path])
        except OSError as e:
            self.status.setText(f"打开目录失败: {e}")

    def _delete_selected(self):
        path = self._selected_path()
        if not path:
            return
        if not self._is_within_root(path):
            self.status.setText("拒绝删除: 路径不在导出目录内")
            return
        if os.path.islink(path):
            self.status.setText("拒绝删除符号链接")
            return
        if os.path.isdir(path):
            self.status.setText("拒绝删除文件夹")
            return
        if not os.path.isfile(path):
            self.status.setText("文件不存在")
            return
        ret = QMessageBox.question(
            self, "确认删除",
            f"删除文件？\n{path}\n此操作不可恢复。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ret != QMessageBox.Yes:
            self.status.setText("已取消删除")
            return
        # 确认后二次检查
        if not os.path.isfile(path) or os.path.islink(path):
            self.status.setText("文件状态已变化，拒绝删除")
            return
        if not self._is_within_root(path):
            self.status.setText("路径已变化，拒绝删除")
            return
        try:
            os.remove(path)
            self.status.setText("已删除")
            self._load_list()
        except OSError as e:
            self.status.setText(f"删除失败: {e}")
