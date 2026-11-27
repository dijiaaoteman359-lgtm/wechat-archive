# -*- coding: utf-8 -*-
"""关于页面：产品信息、能力边界与使用提示。"""
import os
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QFrame, QPushButton, QMessageBox)
from PySide6.QtCore import Qt, Signal
from gui.version import VERSION_LABEL, BUILD_DATE


class AboutPage(QWidget):
    open_readme = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 34, 40, 30)
        layout.setSpacing(12)

        eyebrow = QLabel("ARCHIVE  /  ABOUT")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("关于")
        title.setObjectName("pageTitle")
        subtitle = QLabel("微信聊天记录管理助手 · 本地只读导出与检索工具")
        subtitle.setObjectName("pageSubtitle")
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(4)

        hero = QFrame()
        hero.setObjectName("aboutHero")
        hv = QVBoxLayout(hero)
        hv.setContentsMargins(24, 22, 24, 22)
        hv.setSpacing(8)
        name = QLabel("微信聊天记录管理助手")
        name.setObjectName("aboutName")
        version = QLabel("%s  ·  构建日期 %s" % (VERSION_LABEL, BUILD_DATE))
        version.setObjectName("muted")
        desc = QLabel(
            "面向 Windows 的本地微信聊天记录浏览、搜索与归档工具。"
            "所有读取与导出均在本机完成，不上传聊天内容，不修改微信原始数据库。"
            "Android 手机版可导入桌面端 JSON 档案，在手机上离线阅读。"
        )
        desc.setObjectName("aboutDescription")
        desc.setWordWrap(True)
        hv.addWidget(name)
        hv.addWidget(version)
        hv.addWidget(desc)
        layout.addWidget(hero)

        grid = QHBoxLayout()
        grid.setSpacing(14)
        grid.addWidget(self._card("真实数据", "连接本机微信数据目录，读取消息会话与聊天记录。"), 1)
        grid.addWidget(self._card("多格式归档", "支持 HTML、TXT、JSON、CSV、XLSX 与媒体文件归档。"), 1)
        grid.addWidget(self._card("边界清晰", "原始数据库只读；导出写入独立目录，不覆盖既有文件。"), 1)
        layout.addLayout(grid)

        notes = QFrame()
        notes.setObjectName("settingsCard")
        nv = QVBoxLayout(notes)
        nv.setContentsMargins(22, 18, 22, 20)
        nv.setSpacing(8)
        section = QLabel("使用说明")
        section.setObjectName("sectionTitle")
        nv.addWidget(section)
        for text in (
            "1. 在“设置”中选择微信数据目录；留空时自动检测。",
            "2. 首次连接会在后台解析数据库，耗时取决于数据量。",
            "3. 在“聊天导出”勾选会话与格式，导出到独立时间目录。",
            "4. 在“聊天搜索”按关键词、日期与会话范围检索，结果可导出 HTML。",
        ):
            label = QLabel(text)
            label.setObjectName("bodyText")
            label.setWordWrap(True)
            nv.addWidget(label)

        actions = QHBoxLayout()
        readme = QPushButton("打开项目说明")
        readme.setObjectName("secondaryButton")
        readme.clicked.connect(self._open_readme)
        actions.addWidget(readme)
        actions.addStretch()
        copy = QLabel("本工具不提供账号登录、发送消息或云端同步能力")
        copy.setObjectName("muted")
        actions.addWidget(copy)
        nv.addLayout(actions)
        layout.addWidget(notes)
        layout.addStretch()

    def _card(self, title, body):
        card = QFrame()
        card.setObjectName("aboutCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(6)
        t = QLabel(title)
        t.setObjectName("cardTitle")
        b = QLabel(body)
        b.setObjectName("muted")
        b.setWordWrap(True)
        b.setAlignment(Qt.AlignTop)
        v.addWidget(t)
        v.addWidget(b)
        return card

    def _open_readme(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        for name in ("README.md", "使用说明.md"):
            path = os.path.join(root, name)
            if os.path.exists(path):
                try:
                    os.startfile(path)
                    return
                except OSError:
                    break
        QMessageBox.information(self, "项目说明", "未找到 README.md 或 使用说明.md。")
