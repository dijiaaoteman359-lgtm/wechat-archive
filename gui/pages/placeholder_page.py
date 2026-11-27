# -*- coding: utf-8 -*-
"""开发中占位页面"""
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PySide6.QtCore import Qt


class PlaceholderPage(QWidget):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        l = QLabel(f"{title}\n\n该功能正在开发中")
        l.setAlignment(Qt.AlignCenter)
        l.setStyleSheet("font-size: 18px; color: #999;")
        layout.addWidget(l)
