# -*- coding: utf-8 -*-
"""GUI 入口。"""
import os
import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from PySide6.QtGui import QFontDatabase, QFont, QIcon


def _resource_path(*parts):
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def _load_cjk_fonts():
    """优先加载系统中文字体，保证打包后界面字形稳定。"""
    for path in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msyhl.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\NotoSansSC-VF.ttf",
        r"C:\Windows\Fonts\NotoSerifSC-VF.ttf",
        r"C:\Windows\Fonts\georgia.ttf",
    ):
        if os.path.exists(path):
            QFontDatabase.addApplicationFont(path)
    app_font = QFont("Microsoft YaHei UI", 10)
    if not app_font.exactMatch():
        app_font = QFont("Microsoft YaHei", 10)
    # 固定使用整数磅值与完整字形提示，避免 150% 缩放下的半像素模糊和过度锐化。
    app_font.setPointSize(10)
    app_font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    app_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app_font.setKerning(True)
    QApplication.setFont(app_font)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("WeChatExport")
    app.setOrganizationName("WeChatExportTool")
    icon_path = _resource_path("assets", "app.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    _load_cjk_fonts()
    from gui.theme import GLOBAL_QSS
    app.setStyleSheet(GLOBAL_QSS)

    from gui.config import get_wechat_db_dir, get_wechat_account
    from gui.data_source.real import WeChatDataSourceFactory
    factory = WeChatDataSourceFactory(
        db_dir_provider=get_wechat_db_dir,
        account_provider=get_wechat_account,
    )
    from gui.main_window import MainWindow
    win = MainWindow(factory=factory)
    win.show()

    if "--smoke-test" in sys.argv:
        QTimer.singleShot(1800, app.quit)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
