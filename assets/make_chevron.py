# -*- coding: utf-8 -*-
"""生成桌面端 QComboBox 使用的黄铜色下拉箭头（透明 PNG）。"""
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "assets" / "chevron_down.png"


def main():
    image = QImage(36, 22, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor("#8A6A3B"))
    pen.setWidthF(2.4)
    pen.setCapStyle(Qt.FlatCap)
    painter.setPen(pen)
    painter.drawPolyline([QPointF(11, 8), QPointF(18, 15), QPointF(25, 8)])
    painter.end()
    image.save(str(TARGET))
    print(TARGET, TARGET.stat().st_size)


if __name__ == "__main__":
    main()
