# -*- coding: utf-8 -*-
"""导出后台 Worker（演示用，虚构数据）。"""
import time
from PySide6.QtCore import QThread, Signal


class ExportWorker(QThread):
    """模拟导出任务，验证信号通信和取消机制。"""

    progress = Signal(int, int, str)   # current, total, chat_name
    log = Signal(str)
    finished_ok = Signal(dict)          # {"done": n, "skipped": n}
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, chats, formats, out_dir, parent=None):
        super().__init__(parent)
        self.chats = chats          # list of (name, count)
        self.formats = formats
        self.out_dir = out_dir
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            total = len(self.chats)
            done = 0
            skipped = 0
            for i, (name, count) in enumerate(self.chats):
                if self._cancel:
                    self.log.emit("任务已取消")
                    self.cancelled.emit()
                    return
                self.progress.emit(i + 1, total, name)
                self.log.emit(f"[{i+1}/{total}] 处理「{name}」({count} 条)...")
                # 模拟处理耗时
                time.sleep(0.3)
                if count == 0:
                    skipped += 1
                    self.log.emit("    无消息，跳过")
                else:
                    done += 1
                    self.log.emit(f"    ✔ 完成，格式: {','.join(self.formats)}")
            self.finished_ok.emit({"done": done, "skipped": skipped})
        except Exception as e:
            self.failed.emit(str(e))
