# -*- coding: utf-8 -*-
"""首页：私密档案式的产品概览与三个工作入口。"""
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QFrame, QGridLayout, QPushButton)
from PySide6.QtCore import Qt, Signal
from gui.version import VERSION_LABEL


class HomePage(QWidget):
    open_export = Signal()
    open_search = Signal()
    open_files = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 34, 40, 30)
        layout.setSpacing(14)

        hero = QFrame()
        hero.setObjectName("homeHero")
        hv = QHBoxLayout(hero)
        hv.setContentsMargins(0, 0, 0, 24)
        hv.setSpacing(28)

        left = QVBoxLayout()
        left.setSpacing(7)
        eyebrow = QLabel("PRIVATE ARCHIVE  /  001")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("微信聊天记录\n管理助手")
        title.setObjectName("pageTitle")
        subtitle = QLabel("在本机浏览、检索与归档微信聊天记录。原始数据库只读，导出结果独立存放。")
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        left.addWidget(eyebrow)
        left.addWidget(title)
        left.addWidget(subtitle)

        chips = QHBoxLayout()
        chips.setSpacing(12)
        for text in ("本地只读", "多格式导出", "时间范围筛选", "媒体归档"):
            chip = QLabel(text)
            chip.setObjectName("chip")
            chips.addWidget(chip)
        chips.addStretch()
        left.addSpacing(4)
        left.addLayout(chips)
        hv.addLayout(left, 1)

        seal = QFrame()
        seal.setObjectName("heroSeal")
        seal.setFixedSize(142, 142)
        sv = QVBoxLayout(seal)
        sv.setContentsMargins(10, 10, 10, 10)
        sv.setSpacing(2)
        letter = QLabel("W")
        letter.setObjectName("heroSealLetter")
        letter.setAlignment(Qt.AlignCenter)
        meta = QLabel("SINCE 2026\nLOCAL ONLY\n" + VERSION_LABEL)
        meta.setObjectName("heroSealMeta")
        meta.setAlignment(Qt.AlignCenter)
        sv.addStretch()
        sv.addWidget(letter)
        sv.addWidget(meta)
        sv.addStretch()
        hv.addWidget(seal, 0, Qt.AlignTop)
        layout.addWidget(hero)

        head = QHBoxLayout()
        section = QLabel("工作台")
        section.setObjectName("sectionTitle")
        hint = QLabel("THREE PATHS  /  03")
        hint.setObjectName("eyebrow")
        head.addWidget(section)
        head.addStretch()
        head.addWidget(hint)
        layout.addLayout(head)

        grid = QGridLayout()
        grid.setSpacing(14)
        cards = [
            ("01", "聊天导出", "选择会话与时间范围，导出 HTML、TXT、CSV、JSON、XLSX，并归档视频和文件。", "开始导出", self.open_export),
            ("02", "聊天搜索", "跨会话检索关键词，可按会话和日期限定范围，结果一键导出 HTML。", "开始搜索", self.open_search),
            ("03", "文件管理", "查看导出目录中的归档文件，快速打开或清理不需要的结果。", "查看文件", self.open_files),
        ]
        for i, (index, name, desc, action, sig) in enumerate(cards):
            card = self._make_card(index, name, desc, action, sig)
            grid.addWidget(card, 0, i)
        layout.addLayout(grid)

        steps = QHBoxLayout()
        steps.setSpacing(18)
        for i, (title_text, body) in enumerate((
            ("连接数据", "在设置中选择微信数据目录，留空自动检测。"),
            ("选择范围", "按会话与日期筛选，先确认消息量再开始。"),
            ("导出归档", "结果写入独立时间目录，原库全程只读。"),
        ), 1):
            steps.addWidget(self._step(i, title_text, body), 1)
        layout.addSpacing(2)
        layout.addLayout(steps)
        layout.addStretch()

    def _make_card(self, index, title, desc, action, sig):
        frame = QFrame()
        frame.setObjectName("homeCard")
        v = QVBoxLayout(frame)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(8)

        row = QHBoxLayout()
        idx = QLabel(index)
        idx.setObjectName("cardIndex")
        row.addWidget(idx)
        row.addSpacing(4)
        title_label = QLabel(title)
        title_label.setObjectName("cardTitle")
        row.addWidget(title_label)
        row.addStretch()
        v.addLayout(row)

        desc_label = QLabel(desc)
        desc_label.setObjectName("bodyText")
        desc_label.setWordWrap(True)
        desc_label.setMinimumHeight(48)
        v.addWidget(desc_label)

        btn = QPushButton(action)
        btn.setObjectName("secondaryButton")
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(sig.emit)
        v.addWidget(btn, alignment=Qt.AlignLeft)
        return frame

    def _step(self, number, title, body):
        frame = QFrame()
        frame.setObjectName("stepCard")
        h = QHBoxLayout(frame)
        h.setContentsMargins(0, 12, 12, 4)
        h.setSpacing(10)
        n = QLabel("%02d" % number)
        n.setObjectName("stepNumber")
        n.setFixedSize(28, 28)
        n.setAlignment(Qt.AlignCenter)
        h.addWidget(n)
        v = QVBoxLayout()
        v.setSpacing(2)
        t = QLabel(title)
        t.setObjectName("fieldLabel")
        b = QLabel(body)
        b.setObjectName("muted")
        b.setWordWrap(True)
        v.addWidget(t)
        v.addWidget(b)
        h.addLayout(v, 1)
        return frame
