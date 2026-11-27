# -*- coding: utf-8 -*-
"""重新生成桌面端六页 UI 预览图。"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv)
app.setStyle("Fusion")

from gui.main import _load_cjk_fonts  # noqa: E402

_load_cjk_fonts()

from gui.theme import GLOBAL_QSS  # noqa: E402

app.setStyleSheet(GLOBAL_QSS)

from gui.data_source import FakeIsolatedDataSourceFactory  # noqa: E402
from gui.main_window import MainWindow  # noqa: E402

preview_factory = FakeIsolatedDataSourceFactory(
    raw_chats=[
        {"username": "demo_zhang", "name": "张三", "message_count": 1234},
        {"username": "demo_li", "name": "李四", "message_count": 567},
        {"username": "demo_work", "name": "工作群", "message_count": 8901},
        {"username": "demo_family", "name": "家庭群", "message_count": 2345},
        {"username": "demo_file", "name": "文件传输助手", "message_count": 0},
        {"username": "demo_wang", "name": "王五", "message_count": 0},
    ],
    messages={},
)
win = MainWindow(factory=preview_factory)
win.resize(1180, 760)
win.show()
app.processEvents()

OUT = ROOT / "reports" / "ui_preview"
OUT.mkdir(parents=True, exist_ok=True)


def settle(seconds=0.45):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


settle(0.8)
for key in ("home", "export", "search", "files", "settings", "about"):
    win._switch(key)
    win.repaint()
    settle(0.9 if key == "search" else 0.35)
    win.grab().save(str(OUT / (key + ".png")))
    print(key, (OUT / (key + ".png")).stat().st_size)

win.close()
app.processEvents()
