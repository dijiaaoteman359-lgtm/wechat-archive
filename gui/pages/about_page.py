# -*- coding: utf-8 -*-
"""关于页面：产品信息、作者版权、联系方式、声明与使用提示。"""
import os
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QPushButton,
    QMessageBox, QScrollArea,
)
from PySide6.QtCore import Qt, Signal
from gui.version import VERSION_LABEL, BUILD_DATE

ABOUT_LETTER = (
    "有些对话，当时寻常，后来珍贵。",
    "我希望，每一段值得留存的交流，都能被妥善保存、整理与重新寻回。"
    "无论是日常的只言片语，还是多年以前的故人旧事，都不该因为时间流逝、设备更替而轻易散失。",
    "这是一款关于聊天记录整理与归档的工具。所有数据留在本机，所有选择权交还给使用者。",
    "愿那些走过的日子，仍有迹可循；愿每一次回望，都能找到来时的路。",
)


class AboutPage(QWidget):
    open_readme = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setObjectName("aboutScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        content = QWidget()
        content.setObjectName("aboutContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(40, 34, 40, 30)
        layout.setSpacing(12)
        scroll.setWidget(content)

        eyebrow = QLabel("ARCHIVE  /  ABOUT")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("关于")
        title.setObjectName("pageTitle")
        subtitle = QLabel("微信档案 · 本地只读导出与检索工具")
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
        name = QLabel("微信档案")
        name.setObjectName("aboutName")
        version = QLabel("%s  ·  构建于 %s  ·  本地只读" % (VERSION_LABEL, BUILD_DATE))
        version.setObjectName("muted")
        desc = QLabel(
            "面向 Windows 的本地微信聊天记录浏览、搜索与归档工具。"
            "所有读取与导出均在本机完成，不上传聊天内容，不修改微信原始数据库。"
        )
        desc.setObjectName("aboutDescription")
        desc.setWordWrap(True)
        hv.addWidget(name)
        hv.addWidget(version)
        hv.addWidget(desc)
        layout.addWidget(hero)

        layout.addWidget(self._letter_card())

        grid = QHBoxLayout()
        grid.setSpacing(14)
        grid.addWidget(self._card("真实数据", "连接本机微信数据目录，读取消息会话与聊天记录。"), 1)
        grid.addWidget(self._card("多格式归档", "支持 HTML、TXT、JSON、CSV、XLSX 与媒体文件归档。"), 1)
        grid.addWidget(self._card("边界清晰", "原始数据库只读；导出写入独立目录，不覆盖既有文件。"), 1)
        layout.addLayout(grid)

        layout.addWidget(self._contact_card())
        layout.addWidget(self._declaration_card())
        layout.addWidget(self._usage_card())
        layout.addStretch(1)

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

    def _letter_card(self):
        card = QFrame()
        card.setObjectName("aboutLetter")
        v = QVBoxLayout(card)
        v.setContentsMargins(24, 20, 24, 22)
        v.setSpacing(9)

        title = QLabel("作者的话")
        title.setObjectName("sectionTitle")
        v.addWidget(title)

        for text in ABOUT_LETTER:
            label = QLabel(text)
            label.setObjectName("aboutPoem")
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v.addWidget(label)

        signature = QLabel("— 纸鱼")
        signature.setObjectName("muted")
        signature.setAlignment(Qt.AlignRight)
        v.addWidget(signature)
        return card

    def _contact_card(self):
        card = QFrame()
        card.setObjectName("aboutCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(22, 18, 22, 20)
        v.setSpacing(8)

        title = QLabel("作者与联系方式")
        title.setObjectName("sectionTitle")
        v.addWidget(title)

        info = QLabel(
            "作者：纸鱼\n"
            "个人著作权：© 2026 纸鱼。保留所有权利。\n"
            "微信：manage2613\n"
            "QQ：2262150240\n"
            "邮箱：wenziyu101@163.com"
        )
        info.setObjectName("aboutContact")
        info.setWordWrap(True)
        info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(info)

        legal = QLabel(
            "自研代码采用 MIT License（见根目录 LICENSE）。"
            "第三方组件 wechatauto-replica 使用 Apache-2.0；PySide6 / Qt 遵循其各自许可证。"
        )
        legal.setObjectName("aboutLegal")
        legal.setWordWrap(True)
        v.addWidget(legal)
        return card

    def _declaration_card(self):
        card = QFrame()
        card.setObjectName("aboutCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(22, 18, 22, 20)
        v.setSpacing(8)

        title = QLabel("声明")
        title.setObjectName("sectionTitle")
        v.addWidget(title)

        paragraphs = (
            "本工具是个人开发的本地聊天记录整理与归档工具，不是腾讯官方产品。"
            "微信及相关名称、标识归腾讯公司所有；本工具与腾讯公司不存在隶属、授权或合作关系。",
            "本工具仅用于整理使用者本人有权访问的聊天记录。请勿用于侵犯他人隐私、"
            "绕过访问控制、窃取数据或其他违法违规用途。",
            "所有数据处理均在本机完成；本工具不收集、不上传、不共享聊天内容，"
            "不提供账号登录、消息发送或云端同步能力。",
            "软件按“现状”提供，作者不对数据丢失、第三方软件兼容性或使用后果作出保证；"
            "使用前请自行备份原始数据。",
        )
        for text in paragraphs:
            label = QLabel(text)
            label.setObjectName("aboutLegal")
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v.addWidget(label)
        return card

    def _usage_card(self):
        card = QFrame()
        card.setObjectName("settingsCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(22, 18, 22, 20)
        v.setSpacing(8)

        title = QLabel("使用说明")
        title.setObjectName("sectionTitle")
        v.addWidget(title)

        for text in (
            "1. 在“设置”中选择微信数据目录；留空时自动检测。",
            "2. 首次连接会在后台解析数据库，耗时取决于数据量。",
            "3. 在“聊天导出”勾选会话与格式，导出到独立时间目录。",
            "4. 在“聊天搜索”按关键词、日期与会话范围检索，结果可导出 HTML。",
        ):
            label = QLabel(text)
            label.setObjectName("bodyText")
            label.setWordWrap(True)
            v.addWidget(label)

        note = QLabel("本工具不提供账号登录、发送消息或云端同步能力。")
        note.setObjectName("muted")
        note.setWordWrap(True)
        v.addWidget(note)

        actions = QHBoxLayout()
        readme = QPushButton("打开项目说明")
        readme.setObjectName("secondaryButton")
        readme.clicked.connect(self._open_readme)
        actions.addWidget(readme)
        actions.addStretch()
        v.addLayout(actions)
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
