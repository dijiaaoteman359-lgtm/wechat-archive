# -*- coding: utf-8 -*-
"""统一主题：墨色、骨白与黄铜的私密档案视觉。

设计原则：
- 不依赖阴影与渐变，用纸张底色、细线、字重与留白建立层级；
- 黄铜色只用于索引、选中状态和关键动作，不做大面积装饰；
- 标题使用衬线字体，正文保持高可读的无衬线字体。
"""

import sys
from pathlib import Path

ASSET_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "assets"
CHEVRON_DOWN = (ASSET_DIR / "chevron_down.png").as_posix()

INK = "#1A1B17"
PRIMARY_TEXT = INK
SECONDARY_TEXT = "#67655D"
MUTED_TEXT = "#989487"
PAGE_BG = "#F2EEE5"
CARD_BG = "#FBF8F1"
INPUT_BG = "#FFFCF5"
BORDER = "#D9D2C3"
DIVIDER = "#EAE4D8"
ACCENT = "#8A6A3B"
ACCENT_HOVER = "#6F542E"
ACCENT_SOFT = "#ECE2D0"
DANGER = "#9B4236"
DANGER_SOFT = "#F8EAE5"
DISABLED_TEXT = "#A9A396"
DISABLED_BG = "#EDE9DF"
NAV_BG = "#11120F"
NAV_HOVER = "#1D1E18"
NAV_CHECKED = "#24241D"
NAV_TEXT = "#E9E3D6"
NAV_MUTED = "#918C7E"
NAV_RULE = "#2B2B24"

GLOBAL_QSS = f"""
* {{
    font-family: "Microsoft YaHei UI", "Noto Sans SC", "Segoe UI", sans-serif;
    font-size: 10pt;
    color: {PRIMARY_TEXT};
}}
QMainWindow, QDialog, QWidget#appRoot {{ background: {PAGE_BG}; }}
QWidget#pageStack {{ background: {PAGE_BG}; }}

QWidget#navBar {{
    background: {NAV_BG};
    border-right: 1px solid #080906;
}}
QFrame#navBrand {{ background: transparent; border: none; }}
QFrame#navRule {{ background: {NAV_RULE}; border: none; }}
QLabel#brandLogo {{
    background: transparent;
    color: {NAV_TEXT};
    border: 1px solid {ACCENT};
    border-radius: 0px;
    font-family: "Georgia";
    font-size: 19pt;
    font-weight: 400;
}}
QLabel#brandName {{
    color: #F4EEE1;
    font-family: "Noto Serif SC", "Microsoft YaHei UI";
    font-size: 12pt;
    font-weight: 600;
}}
QLabel#brandSub {{ color: {NAV_MUTED}; font-family: "Georgia"; font-size: 8pt; }}
QLabel#navSection {{ color: {ACCENT}; font-size: 8pt; font-weight: 600; }}
QLabel#navFootnote {{ color: {NAV_MUTED}; font-size: 9pt; }}
QLabel#navVersion {{ color: {NAV_MUTED}; font-family: "Georgia"; font-size: 9pt; }}

QPushButton {{
    background: transparent;
    color: {PRIMARY_TEXT};
    border: 1px solid {BORDER};
    border-radius: 2px;
    padding: 7px 14px;
    min-height: 20px;
}}
QPushButton:hover {{ background: #ECE5D8; border-color: #C8BEAB; }}
QPushButton:pressed {{ background: #E2D9C8; }}
QPushButton:disabled {{
    color: {DISABLED_TEXT}; background: {DISABLED_BG};
    border: 1px solid #E2DCCF;
}}
QPushButton:focus {{ outline: none; }}

QPushButton#primaryButton {{
    background: {INK}; color: #FAF4E7;
    border: 1px solid {INK};
    font-weight: 600;
    padding: 9px 22px;
}}
QPushButton#primaryButton:hover {{ background: #2A2B24; border-color: #2A2B24; }}
QPushButton#primaryButton:pressed {{ background: #0F100D; }}
QPushButton#primaryButton:disabled {{
    background: #CFC9BC; color: #F7F2E7; border: 1px solid #CFC9BC;
}}

QPushButton#secondaryButton {{
    background: transparent; color: {PRIMARY_TEXT};
    border: 1px solid {BORDER};
}}
QPushButton#secondaryButton:hover {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
QPushButton#secondaryButton:disabled {{
    background: {DISABLED_BG}; color: {DISABLED_TEXT}; border-color: #E2DCCF;
}}

QPushButton#dangerButton {{
    background: transparent; color: {DANGER};
    border: 1px solid #DCC4BD;
}}
QPushButton#dangerButton:hover {{ background: {DANGER_SOFT}; border-color: #C99E95; }}
QPushButton#dangerButton:disabled {{
    background: {DISABLED_BG}; color: {DISABLED_TEXT}; border-color: #E2DCCF;
}}

QPushButton#navButton {{
    text-align: left;
    padding-left: 16px;
    border: none;
    border-left: 2px solid transparent;
    border-radius: 0px;
    background: transparent;
    color: {NAV_TEXT};
    min-height: 24px;
    font-size: 10pt;
}}
QPushButton#navButton:hover:!checked {{ background: {NAV_HOVER}; }}
QPushButton#navButton:checked {{
    background: {NAV_CHECKED};
    border-left: 2px solid {ACCENT};
    padding-left: 14px;
    color: #FFF9EC;
    font-weight: 600;
}}

QFrame#panel, QFrame#settingsCard, QFrame#logCard, QFrame#aboutCard {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: 2px;
}}
QFrame#aboutLetter {{
    background: #F7F2E8;
    border: 1px solid {BORDER};
    border-left: 3px solid {ACCENT};
    border-radius: 0px;
}}
QScrollArea#aboutScroll {{
    background: {PAGE_BG};
    border: none;
}}
QWidget#aboutContent {{ background: {PAGE_BG}; }}
QFrame#aboutHero {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {BORDER};
    border-radius: 0px;
}}
QFrame#homeHero {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {BORDER};
    border-radius: 0px;
}}
QFrame#heroSeal {{
    background: transparent;
    border: 1px solid {BORDER};
    border-radius: 0px;
}}
QFrame#homeCard {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: 2px;
}}
QFrame#stepCard {{
    background: transparent;
    border: none;
    border-top: 1px solid {BORDER};
    border-radius: 0px;
}}
QLabel#heroSealLetter {{
    color: {ACCENT};
    font-family: "Georgia";
    font-size: 28pt;
}}
QLabel#heroSealMeta {{ color: {MUTED_TEXT}; font-family: "Georgia"; font-size: 8pt; }}
QLabel#chip {{
    background: transparent;
    border: none;
    border-bottom: 1px solid {ACCENT};
    border-radius: 0px;
    color: {ACCENT};
    padding: 2px 8px 4px 0px;
    font-size: 9pt;
}}
QLabel#stepNumber {{
    background: transparent;
    color: {ACCENT};
    border: 1px solid {ACCENT};
    border-radius: 0px;
    font-family: "Georgia";
    font-weight: 400;
    font-size: 9pt;
}}
QLabel#cardIndex {{
    color: {ACCENT};
    font-family: "Georgia";
    font-size: 9pt;
}}

QLineEdit, QComboBox, QDateEdit, QTextEdit, QSpinBox {{
    background: {INPUT_BG};
    border: 1px solid {BORDER};
    border-radius: 2px;
    padding: 7px 10px;
    color: {PRIMARY_TEXT};
    min-height: 20px;
    selection-background-color: {ACCENT};
    selection-color: #FFF9EC;
}}
QDateEdit {{
    padding: 5px 10px;
    font-family: "Microsoft YaHei UI", "Noto Sans SC", "Segoe UI", sans-serif;
    font-size: 10pt;
}}
QDateEdit::drop-down {{
    border: none;
    width: 0px;
    background: transparent;
}}
QDateEdit::down-arrow {{
    image: none;
    width: 0px;
    height: 0px;
}}
QComboBox {{
    padding-right: 30px;
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 28px;
    border: none;
    background: transparent;
}}
QComboBox::down-arrow {{
    image: url("{CHEVRON_DOWN}");
    width: 12px;
    height: 7px;
}}
QSpinBox#limitSpin::up-button, QSpinBox#limitSpin::down-button {{
    width: 0px;
    border: none;
    background: transparent;
}}
QSpinBox#limitSpin::up-arrow, QSpinBox#limitSpin::down-arrow {{
    image: none;
    width: 0px;
    height: 0px;
}}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QTextEdit:focus, QSpinBox:focus {{
    border: 1px solid {ACCENT};
}}
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled,
QTextEdit:disabled, QSpinBox:disabled {{
    background: {DISABLED_BG}; color: {DISABLED_TEXT}; border: 1px solid #E2DCCF;
}}
QComboBox QAbstractItemView {{
    background: {CARD_BG}; border: 1px solid {BORDER};
    selection-background-color: {ACCENT_SOFT}; selection-color: {PRIMARY_TEXT};
    padding: 4px;
}}

QListWidget, QTableWidget {{
    background: {CARD_BG};
    border: 1px solid {BORDER};
    border-radius: 2px;
    outline: none;
    gridline-color: {DIVIDER};
    alternate-background-color: #F8F4EC;
}}
QListWidget::item {{
    padding: 10px 10px;
    border-bottom: 1px solid {DIVIDER};
    border-radius: 0px;
}}
QListWidget::item:hover {{ background: #F4EDDF; }}
QListWidget::item:selected {{ background: {ACCENT_SOFT}; color: {PRIMARY_TEXT}; }}
QTableWidget::item {{ padding: 7px 6px; }}
QTableWidget::item:selected {{ background: {ACCENT_SOFT}; color: {PRIMARY_TEXT}; }}
QHeaderView::section {{
    background: {PAGE_BG};
    color: {SECONDARY_TEXT};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 8px 6px;
    font-weight: 600;
}}

QCalendarWidget QWidget {{ alternate-background-color: #F8F4EC; }}
QCalendarWidget QToolButton {{
    background: transparent; color: {PRIMARY_TEXT}; border: none;
    padding: 6px; icon-size: 16px;
}}
QCalendarWidget QToolButton:hover {{ background: {ACCENT_SOFT}; border-radius: 2px; }}
QCalendarWidget QToolButton::menu-button {{ width: 20px; }}
QCalendarWidget QMenu {{ background: {CARD_BG}; border: 1px solid {BORDER}; }}
QCalendarWidget QSpinBox {{ background: {INPUT_BG}; border: 1px solid {BORDER}; padding: 2px; }}
QCalendarWidget QAbstractItemView {{
    background: {CARD_BG}; color: {PRIMARY_TEXT};
    selection-background-color: {ACCENT}; selection-color: #FFF9EC;
}}
QCalendarWidget QWidget#qt_calendar_navigationbar {{
    background: {CARD_BG}; border-bottom: 1px solid {BORDER};
}}

QGroupBox {{
    border: none;
    border-radius: 0;
    margin-top: 8px;
    padding: 8px 0 0 0;
    font-weight: normal;
    background: transparent;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 0;
    padding: 0 0 4px 0;
    color: {SECONDARY_TEXT};
    background: transparent;
    font-weight: 600;
}}

QCheckBox {{ spacing: 7px; padding: 2px; }}
QCheckBox::indicator {{
    width: 15px; height: 15px;
    border: 1px solid #C7BEAD;
    border-radius: 1px;
    background: {INPUT_BG};
}}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{ background: {INK}; border: 1px solid {INK}; }}

QProgressBar {{
    border: none;
    border-radius: 0px;
    text-align: center;
    background: #E7E0D2;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 0px; }}

QLabel#eyebrow {{ color: {ACCENT}; font-family: "Georgia"; font-size: 9pt; }}
QLabel#pageTitle {{
    font-family: "Noto Serif SC", "Microsoft YaHei UI";
    font-size: 24pt;
    font-weight: 600;
    color: {INK};
}}
QLabel#pageSubtitle {{ font-size: 10pt; color: {SECONDARY_TEXT}; }}
QLabel#sectionTitle {{
    font-family: "Noto Serif SC", "Microsoft YaHei UI";
    font-size: 12pt;
    font-weight: 600;
    color: {INK};
}}
QLabel#fieldLabel {{ font-size: 9pt; color: {SECONDARY_TEXT}; font-weight: 600; }}
QLabel#muted, QLabel#secondary {{ color: {SECONDARY_TEXT}; }}
QLabel#bodyText {{ color: {SECONDARY_TEXT}; font-size: 10pt; }}
QLabel#cardTitle {{
    font-family: "Noto Serif SC", "Microsoft YaHei UI";
    font-size: 12pt;
    font-weight: 600;
    color: {INK};
}}
QLabel#aboutName {{
    font-family: "Noto Serif SC", "Microsoft YaHei UI";
    font-size: 20pt;
    font-weight: 500;
    color: {INK};
}}
QLabel#aboutDescription {{ font-size: 10pt; color: {SECONDARY_TEXT}; }}
QLabel#aboutPoem {{
    color: #4F4C43;
    font-family: "Noto Serif SC", "Microsoft YaHei UI";
    font-size: 10pt;
}}
QLabel#aboutContact {{ color: {PRIMARY_TEXT}; font-size: 10pt; }}
QLabel#aboutLegal {{ color: {SECONDARY_TEXT}; font-size: 10pt; }}

QStatusBar {{ background: {PAGE_BG}; color: {SECONDARY_TEXT}; border-top: 1px solid {BORDER}; }}
QStatusBar::item {{ border: none; }}

QScrollBar:vertical {{ background: transparent; width: 9px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #C9C1B1; border-radius: 2px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: #B3A995; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 9px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #C9C1B1; border-radius: 2px; min-width: 24px; }}
QScrollBar::handle:horizontal:hover {{ background: #B3A995; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
"""
