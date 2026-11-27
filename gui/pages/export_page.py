# -*- coding: utf-8 -*-
"""聊天导出页面。"""

import os
import time

from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QCheckBox,
    QLineEdit,
    QPushButton,
    QProgressBar,
    QTextEdit,
    QGroupBox,
    QDateEdit,
    QFileDialog,
    QFrame,
    QSpinBox,
    QAbstractSpinBox,
    QSizePolicy,
)
from PySide6.QtCore import Qt, QDate, QSize, QTimer, Signal
from PySide6.QtGui import QFont

from gui.workers.export_worker import ExportWorker
from gui.workers.chat_list_loader import ChatListLoader
from gui.config import get_output_dir, test_dir_writable

# E4：启动状态确认与 join 确认窗口（毫秒）。均为非阻塞 QTimer 轮询，主线程不长时间等待。
START_CONFIRM_MS = 2000
START_POLL_MS = 50
START_UNKNOWN_POLL_MS = 200
JOIN_CONFIRM_MS = 2000
JOIN_POLL_MS = 10
JOIN_UNKNOWN_POLL_MS = 200


class ExportPage(QWidget):
    """聊天导出页面：无工厂时使用演示数据，注入工厂时使用真实微信数据。"""

    # 页面后台状态发生变化时通知 MainWindow 统一重新评估关闭；页面不自行关闭窗口。
    background_state_changed = Signal()

    def __init__(self, parent=None, data_source_factory=None):
        super().__init__(parent)

        self._worker = None
        self._worker_meta = None
        self._pending_close = False
        self._cleanup_pending = False
        self._using_custom_dir = False
        self._pending_default_dir = None
        self._selected_names = set()
        self._all_chats = []
        self._factory = data_source_factory
        self._real_mode = data_source_factory is not None
        self._catalog_loader = None
        self._catalog_loaded = False
        self._catalog_status = ""

        self._build()
        if not self._real_mode:
            self._load_demo_chats()

    # ---- E4：后台记录元数据 ----
    @staticmethod
    def _new_meta():
        return {
            "started": False,
            "finished": False,
            "join_confirmed": False,
            "start_state": "accepted",  # accepted/running/finished/never_started/unknown
            "cancel_sent": False,
            "start_deadline": 0.0,
            "join_deadline": 0.0,
            "start_timer": None,
            "join_timer": None,
        }

    @staticmethod
    def _thread_state(thread):
        """有界读取线程状态；任一属性访问异常都记录，不据此反推线程结束。"""
        res = {"running": None, "finished": None, "wait0": None, "error": None}
        try:
            res["running"] = bool(thread.isRunning())
        except Exception as exc:
            res["error"] = exc
        try:
            res["finished"] = bool(thread.isFinished())
        except Exception as exc:
            res["error"] = exc
        try:
            res["wait0"] = bool(thread.wait(0))
        except Exception as exc:
            res["error"] = exc
        return res

    def _classify_start(self, meta, st):
        # 第一优先级：已完成（finished 信号或 isFinished()）优先于运行态判断。
        if meta["finished"] or st["finished"] is True:
            return "finished"
        # 第二优先级：仅 isRunning()==True 判为运行中；started 记录不代表当前仍在运行。
        if st["running"] is True:
            return "running"
        # 第三优先级：曾收到 started，但当前既非运行也非完成 → 状态冲突，进入不明。
        if meta["started"]:
            return "unknown"
        # 第四优先级：确定未启动的联合证据（期限约束在 tick 中执行）。
        if st["wait0"] is True and st["finished"] is False and st["running"] is False:
            return "never_started"
        # 状态 D：状态不明
        return "unknown"

    def _record_matches(self, worker, meta):
        """定时器回调绑定具体任务；若当前记录已不是该任务，判定为过期回调。"""
        return self._worker is worker and self._worker_meta is meta

    def _meta_busy(self, meta):
        if meta is None:
            return False
        if meta["start_state"] in ("accepted", "running", "finished", "unknown"):
            return True
        if not meta["join_confirmed"]:
            return True
        return False

    # ---- 按钮/状态复位 ----
    def _restore_buttons(self):
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)

    def _emit_state(self):
        self.background_state_changed.emit()

    # ---- 启动状态确认定时器 ----
    def _start_start_timer(self, worker, meta, interval_ms):
        self._stop_timer(meta, "start_timer")
        timer = QTimer(self)
        timer.setInterval(interval_ms)
        timer.timeout.connect(lambda: self._start_confirm_tick(worker, meta))
        timer.start()
        meta["start_timer"] = timer

    def _start_join_timer(self, worker, meta, interval_ms):
        self._stop_timer(meta, "join_timer")
        timer = QTimer(self)
        timer.setInterval(interval_ms)
        timer.timeout.connect(lambda: self._join_tick(worker, meta))
        timer.start()
        meta["join_timer"] = timer

    @staticmethod
    def _stop_timer(meta, key):
        if meta is None:
            return
        timer = meta.get(key)
        if timer is not None:
            timer.stop()
            timer.deleteLater()
            meta[key] = None

    def _handle_start_exception(self, worker, meta, exc):
        """start() 抛异常：进入有界状态确认；不销毁、不清空引用、不伪造完成。"""
        meta["start_state"] = "pending"
        meta["start_deadline"] = time.monotonic() + START_CONFIRM_MS / 1000.0
        self.stats_label.setText("任务启动异常，正在确认线程状态…")
        self._start_start_timer(worker, meta, START_POLL_MS)

    def _start_confirm_tick(self, worker, meta):
        if not self._record_matches(worker, meta):
            # 过期回调：任务已被后续流程替换，停止本定时器，不操作新任务。
            self._stop_timer(meta, "start_timer")
            return
        st = self._thread_state(worker)
        state = self._classify_start(meta, st)
        now = time.monotonic()

        if state == "finished":
            self._stop_timer(meta, "start_timer")
            meta["start_state"] = "finished"
            self._begin_join(worker, meta)
            return
        if state == "running":
            self._stop_timer(meta, "start_timer")
            meta["start_state"] = "running"
            self._cancel_once(worker, meta)
            return
        if state == "never_started":
            # 确认期限内即使出现未启动组合证据，也继续轮询，避免销毁尚未完成启动的线程。
            if now < meta["start_deadline"]:
                return
            self._stop_timer(meta, "start_timer")
            self._discard_unstarted()
            return

        # 状态 D：仍不明
        if now < meta["start_deadline"]:
            return
        meta["start_state"] = "unknown"
        self._cancel_once(worker, meta)
        self.stats_label.setText("任务启动状态不明，已保留线程引用，等待状态确认…")
        # 超时后转低频检查，直到取得可靠状态；不删除引用、不允许新任务
        self._start_start_timer(worker, meta, START_UNKNOWN_POLL_MS)
        self._emit_state()

    def _discard_unstarted(self):
        """状态 C：确定未启动（且已过确认期限），可安全销毁未启动对象并复位页面。"""
        worker = self._worker
        meta = self._worker_meta
        self._stop_timer(meta, "start_timer")
        self._stop_timer(meta, "join_timer")
        if worker is not None:
            try:
                worker.deleteLater()
            except RuntimeError:
                pass
        self._worker = None
        self._worker_meta = None
        self._cleanup_pending = False
        self._restore_buttons()
        self.stats_label.setText("任务未启动：启动失败")
        self._emit_state()

    # ---- join 确认 ----
    def _begin_join(self, worker, meta):
        # 进入 Join 流程先幂等停止启动确认定时器。
        self._stop_timer(meta, "start_timer")
        if worker is None:
            self._finish_cleanup()
            return
        if meta is None:
            # 即使缺少元数据，也必须先 wait(0) 确认；为其建立安全内部记录，不伪造 join_confirmed。
            meta = self._new_meta()
            self._worker_meta = meta
        try:
            ok = worker.wait(0)
        except Exception:
            ok = False
        if ok:
            meta["join_confirmed"] = True
            self._finish_cleanup()
            return
        meta["join_deadline"] = time.monotonic() + JOIN_CONFIRM_MS / 1000.0
        self._start_join_timer(worker, meta, JOIN_POLL_MS)

    def _join_tick(self, worker, meta):
        if not self._record_matches(worker, meta):
            self._stop_timer(meta, "join_timer")
            return
        try:
            ok = worker.wait(0)
        except Exception:
            ok = False
        if ok:
            self._stop_timer(meta, "join_timer")
            meta["join_confirmed"] = True
            self._finish_cleanup()
            return
        now = time.monotonic()
        if now < meta["join_deadline"]:
            return
        # join 超时：保留引用，转低频检查；不伪造完成、不 deleteLater
        self._start_join_timer(worker, meta, JOIN_UNKNOWN_POLL_MS)
        self._emit_state()

    def _finish_cleanup(self):
        worker = self._worker
        meta = self._worker_meta
        # 最终清理前停止本任务的启动定时器与 Join 定时器。
        self._stop_timer(meta, "start_timer")
        self._stop_timer(meta, "join_timer")
        if worker is not None:
            try:
                worker.deleteLater()
            except RuntimeError:
                pass
        self._worker = None
        self._worker_meta = None
        self._cleanup_pending = False
        if self._pending_default_dir and not self._using_custom_dir:
            self.out_dir_edit.setText(self._pending_default_dir)
        self._pending_default_dir = None
        self._emit_state()

    def _cancel_once(self, worker, meta):
        if worker is None:
            return
        if meta is not None and meta["cancel_sent"]:
            return
        try:
            # 协作取消只是置位取消事件；即使状态属性不可靠（状态不明）也发送一次。
            worker.cancel()
            if meta is not None:
                meta["cancel_sent"] = True
        except RuntimeError:
            pass

    # ---- 页面空闲查询 ----
    def is_background_idle(self):
        if self._worker is not None:
            return False
        if self._catalog_loader is not None:
            return False
        if self._cleanup_pending:
            return False
        if self._meta_busy(self._worker_meta):
            return False
        return True

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 34, 40, 30)
        layout.setSpacing(10)

        eyebrow = QLabel("ARCHIVE  /  EXPORT")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("聊天导出")
        title.setObjectName("pageTitle")
        subtitle = QLabel("选择会话与格式，导出到独立时间目录；原始微信数据库全程只读。")
        subtitle.setObjectName("pageSubtitle")
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(4)

        body = QHBoxLayout()
        body.setSpacing(16)

        left_card = QFrame()
        left_card.setObjectName("panel")
        left = QVBoxLayout(left_card)
        left.setContentsMargins(18, 16, 18, 16)
        left.setSpacing(10)

        header = QHBoxLayout()
        section = QLabel("会话列表")
        section.setObjectName("sectionTitle")
        self.count_label = QLabel("已选 0 / 0")
        self.count_label.setObjectName("muted")
        header.addWidget(section)
        header.addStretch()
        header.addWidget(self.count_label)
        left.addLayout(header)

        self.catalog_label = QLabel("")
        self.catalog_label.setObjectName("muted")
        self.catalog_label.setWordWrap(True)
        if self._real_mode:
            self.catalog_label.setText("切换到本页时自动加载真实会话")
        left.addWidget(self.catalog_label)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索会话名称")
        self.search_edit.textChanged.connect(self._filter_chats)
        left.addWidget(self.search_edit)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.select_all_btn = QPushButton("全选")
        self.select_all_btn.setObjectName("secondaryButton")
        self.select_all_btn.clicked.connect(self._select_all_visible)
        self.clear_btn = QPushButton("取消全选")
        self.clear_btn.setObjectName("secondaryButton")
        self.clear_btn.clicked.connect(self._clear_all_visible)
        self.refresh_btn = QPushButton("刷新会话")
        self.refresh_btn.setObjectName("secondaryButton")
        self.refresh_btn.clicked.connect(self.refresh_chats)
        self.refresh_btn.setVisible(self._real_mode)
        btn_row.addWidget(self.select_all_btn)
        btn_row.addWidget(self.clear_btn)
        btn_row.addWidget(self.refresh_btn)
        btn_row.addStretch()
        left.addLayout(btn_row)

        self.chat_list = QListWidget()
        self.chat_list.setObjectName("chatList")
        self.chat_list.setSelectionMode(QListWidget.NoSelection)
        self.chat_list.setSpacing(2)
        self.chat_list.itemChanged.connect(self._on_item_changed)
        self._populating = False
        left.addWidget(self.chat_list, 1)
        body.addWidget(left_card, 3)

        right_card = QFrame()
        right_card.setObjectName("panel")
        right = QVBoxLayout(right_card)
        right.setContentsMargins(18, 16, 18, 16)
        right.setSpacing(12)

        section2 = QLabel("导出设置")
        section2.setObjectName("sectionTitle")
        right.addWidget(section2)

        fmt_title = QLabel("格式")
        fmt_title.setObjectName("fieldLabel")
        right.addWidget(fmt_title)
        fmt_layout = QHBoxLayout()
        fmt_layout.setSpacing(8)
        self.fmt_checks = {}
        for f in ["html", "txt", "csv", "json", "xlsx"]:
            cb = QCheckBox(f.upper())
            self.fmt_checks[f] = cb
            fmt_layout.addWidget(cb)
        fmt_layout.addStretch()
        right.addLayout(fmt_layout)

        time_group = QGroupBox("时间范围")
        time_group.setMinimumHeight(74)
        time_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        time_row = QHBoxLayout(time_group)
        time_row.setContentsMargins(0, 8, 0, 0)
        time_row.setSpacing(8)
        start_label = QLabel("开始")
        start_label.setObjectName("fieldLabel")
        to_label = QLabel("至")
        to_label.setObjectName("fieldLabel")
        self.start_date = QDateEdit()
        self.start_date.setCalendarPopup(True)
        self.start_date.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.start_date.setDisplayFormat("yyyy-MM-dd")
        self.start_date.setDate(QDate.currentDate().addYears(-5))
        self.start_date.setMinimumWidth(110)
        self.start_date.setFixedHeight(38)
        self.start_date.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.start_date.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.end_date = QDateEdit()
        self.end_date.setCalendarPopup(True)
        self.end_date.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.end_date.setDisplayFormat("yyyy-MM-dd")
        self.end_date.setDate(QDate.currentDate())
        self.end_date.setMinimumWidth(110)
        self.end_date.setFixedHeight(38)
        self.end_date.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.end_date.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        date_font = QFont("Microsoft YaHei UI", 10)
        for field in (self.start_date, self.end_date):
            field.setFont(date_font)
            editor = field.findChild(QLineEdit)
            if editor is not None:
                editor.setFont(date_font)
        time_row.addWidget(start_label)
        time_row.addWidget(self.start_date, 1)
        time_row.addWidget(to_label)
        time_row.addWidget(self.end_date, 1)
        right.addWidget(time_group)

        limit_row = QHBoxLayout()
        limit_label = QLabel("每会话上限")
        limit_label.setObjectName("fieldLabel")
        self.limit_spin = QSpinBox()
        self.limit_spin.setObjectName("limitSpin")
        self.limit_spin.setRange(0, 1000000)
        self.limit_spin.setValue(0)
        self.limit_spin.setSpecialValueText("全部")
        self.limit_spin.setSuffix(" 条")
        self.limit_spin.setToolTip("0 表示导出该会话时间范围内的全部消息")
        limit_row.addWidget(limit_label)
        limit_row.addSpacing(12)
        limit_row.addWidget(self.limit_spin)
        limit_row.addStretch()
        right.addLayout(limit_row)

        out_group = QGroupBox("输出目录")
        out_layout = QHBoxLayout(out_group)
        self.out_dir_edit = QLineEdit()
        self.out_dir_edit.setPlaceholderText("选择导出根目录")
        self.out_dir_edit.textEdited.connect(lambda _: setattr(self, "_using_custom_dir", True))
        browse_btn = QPushButton("浏览")
        browse_btn.setObjectName("secondaryButton")
        browse_btn.clicked.connect(self._browse)
        out_layout.addWidget(self.out_dir_edit, 1)
        out_layout.addWidget(browse_btn)
        right.addWidget(out_group)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        self.start_btn = QPushButton("开始导出")
        self.start_btn.setObjectName("primaryButton")
        self.start_btn.clicked.connect(self._start)
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setObjectName("dangerButton")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel)
        btn_layout.addWidget(self.start_btn, 1)
        btn_layout.addWidget(self.cancel_btn)
        right.addLayout(btn_layout)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        right.addWidget(self.progress)
        self.stats_label = QLabel("就绪")
        self.stats_label.setObjectName("muted")
        self.stats_label.setWordWrap(True)
        right.addWidget(self.stats_label)

        self.open_out_btn = QPushButton("打开最近导出目录")
        self.open_out_btn.setObjectName("secondaryButton")
        self.open_out_btn.setEnabled(False)
        self.open_out_btn.clicked.connect(self._open_last_output)
        right.addWidget(self.open_out_btn)
        self._last_output_dir = ""
        right.addStretch()
        body.addWidget(right_card, 2)
        layout.addLayout(body, 1)

        log_card = QFrame()
        log_card.setObjectName("logCard")
        log_layout = QVBoxLayout(log_card)
        log_layout.setContentsMargins(14, 10, 14, 10)
        log_layout.setSpacing(6)
        log_title = QLabel("运行日志")
        log_title.setObjectName("fieldLabel")
        log_layout.addWidget(log_title)
        self.log_view = QTextEdit()
        self.log_view.setMaximumHeight(120)
        self.log_view.setReadOnly(True)
        log_layout.addWidget(self.log_view)
        layout.addWidget(log_card)

        d = get_output_dir()
        if d:
            self.out_dir_edit.setText(d)

    def apply_default_dir(self, path: str):
        if self._using_custom_dir:
            return
        if self._worker is not None and self._worker.isRunning():
            self._pending_default_dir = path
            return
        self.out_dir_edit.setText(path)

    def ensure_chats_loaded(self):
        if not self._real_mode:
            return
        if self._pending_close:
            return
        if self._catalog_loader is not None or self._catalog_loaded:
            return
        self._start_catalog_loader()

    def refresh_chats(self):
        if not self._real_mode:
            return
        if self._catalog_loader is not None or self._worker is not None:
            self.stats_label.setText("当前有后台任务，暂不能刷新会话")
            return
        self._selected_names.clear()
        self._catalog_loaded = False
        self._start_catalog_loader()

    def _start_catalog_loader(self):
        self.catalog_label.setText("正在读取真实会话，请稍候…")
        self.stats_label.setText("正在连接微信数据源…")
        try:
            loader = ChatListLoader(self._factory)
        except Exception as e:
            self._catalog_loaded = False
            self.catalog_label.setText("会话加载失败: %s" % e)
            return
        loader.chats_ready.connect(self._on_catalog_chats)
        loader.load_failed.connect(self._on_catalog_failed)
        loader.log.connect(self._on_log)
        loader.finished.connect(self._on_catalog_finished)
        self._catalog_loader = loader
        self._emit_state()
        try:
            loader.start()
        except Exception as e:
            self._catalog_loader = None
            loader.deleteLater()
            self.catalog_label.setText("会话加载启动失败: %s" % e)
            self._emit_state()

    def _on_catalog_chats(self, chats, diagnostics):
        self._catalog_loaded = True
        self._all_chats = list(chats)
        self._selected_names.clear()
        if self.search_edit.text().strip():
            self._filter_chats()
        else:
            self._populate_list(self._all_chats)
        anomalies = getattr(diagnostics, "total_anomalies", 0)
        if anomalies:
            self.catalog_label.setText("已加载 %d 个会话，规范化 %d 条异常记录" % (
                len(self._all_chats), anomalies))
        else:
            self.catalog_label.setText("已加载 %d 个真实会话" % len(self._all_chats))
        self.stats_label.setText("会话已就绪，选择格式后开始导出")
        if not self._all_chats:
            self.stats_label.setText("未读取到会话")

    def _on_catalog_failed(self, err):
        self._catalog_loaded = False
        self._all_chats = []
        self._selected_names.clear()
        self._populate_list([])
        self.catalog_label.setText("会话加载失败: %s" % err)
        self.stats_label.setText("未连接微信数据源；请检查设置中的数据目录")

    def _on_catalog_finished(self):
        loader = self._catalog_loader
        if loader is not None:
            try:
                loader.deleteLater()
            except RuntimeError:
                pass
        self._catalog_loader = None
        if not self._catalog_loaded and not self._pending_close:
            self.catalog_label.setText("会话列表未加载；可点击“刷新会话”重试")
        self._emit_state()

    def _load_demo_chats(self):
        self._all_chats = [
            ("张三", 1234), ("李四", 567), ("工作群", 8901),
            ("家庭群", 2345), ("文件传输助手", 0), ("王五", 0),
        ]
        self._populate_list(self._all_chats)

    @staticmethod
    def _chat_name(chat):
        if isinstance(chat, dict):
            return str(chat.get("name") or chat.get("username") or "未命名会话")
        return str(chat[0])

    @staticmethod
    def _chat_count(chat):
        if isinstance(chat, dict):
            try:
                return int(chat.get("message_count", 0))
            except (TypeError, ValueError):
                return 0
        return int(chat[1])

    @staticmethod
    def _chat_key(chat):
        if isinstance(chat, dict):
            return str(chat.get("username") or chat.get("name") or "")
        return str(chat[0])

    def _populate_list(self, chats):
        self._populating = True
        try:
            self.chat_list.clear()
            for chat in chats:
                name = self._chat_name(chat)
                count = self._chat_count(chat)
                key = self._chat_key(chat)
                item = QListWidgetItem("%s    (%s 条)" % (name, count))
                item.setFlags(item.flags() | Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                state = Qt.Checked if key in self._selected_names else Qt.Unchecked
                item.setData(Qt.UserRole, chat)
                item.setCheckState(state)
                item.setSizeHint(QSize(0, 44))
                self.chat_list.addItem(item)
        finally:
            self._populating = False
        self._update_count()

    def _filter_chats(self):
        kw = self.search_edit.text().lower()
        filtered = [c for c in self._all_chats if kw in self._chat_name(c).lower()]
        self._populate_list(filtered)

    def _on_item_changed(self, item):
        if self._populating:
            return
        data = item.data(Qt.UserRole)
        if not data:
            return
        key = self._chat_key(data)
        if item.checkState() == Qt.Checked:
            self._selected_names.add(key)
        else:
            self._selected_names.discard(key)
        self._update_count()

    def _select_all_visible(self):
        self._populating = True
        try:
            for i in range(self.chat_list.count()):
                item = self.chat_list.item(i)
                item.setCheckState(Qt.Checked)
                data = item.data(Qt.UserRole)
                self._selected_names.add(self._chat_key(data))
        finally:
            self._populating = False
        self._update_count()

    def _clear_all_visible(self):
        self._populating = True
        try:
            for i in range(self.chat_list.count()):
                item = self.chat_list.item(i)
                item.setCheckState(Qt.Unchecked)
                data = item.data(Qt.UserRole)
                self._selected_names.discard(self._chat_key(data))
        finally:
            self._populating = False
        self._update_count()

    def _update_count(self):
        total = len(self._all_chats)
        self.count_label.setText(f"已选 {len(self._selected_names)} / {total}")

    def _selected_chats(self):
        return [c for c in self._all_chats if self._chat_key(c) in self._selected_names]

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "选择输出目录", self.out_dir_edit.text() or "")
        if d:
            self.out_dir_edit.setText(d)
            self._using_custom_dir = True

    def _open_last_output(self):
        if self._last_output_dir and os.path.isdir(self._last_output_dir):
            try:
                os.startfile(self._last_output_dir)
            except OSError as e:
                self.stats_label.setText("打开目录失败: %s" % e)

    def _selected_formats(self):
        return [f for f, cb in self.fmt_checks.items() if cb.isChecked()]

    def _start(self):
        chats = self._selected_chats()
        fmts = self._selected_formats()
        if not chats:
            self.stats_label.setText("请至少选择一个会话")
            return
        if not fmts:
            self.stats_label.setText("请至少选择一种格式")
            return
        out_dir = self.out_dir_edit.text().strip()
        if not out_dir:
            self.stats_label.setText("请选择输出目录")
            return
        if self.start_date.date() > self.end_date.date():
            self.stats_label.setText("开始日期不能晚于结束日期")
            return
        if not os.path.isdir(out_dir):
            self.stats_label.setText(f"输出目录不存在: {out_dir}")
            return
        ok, reason = test_dir_writable(out_dir)
        if not ok:
            self.stats_label.setText(f"输出目录不可写: {reason}")
            return
        if self._pending_close:
            self.stats_label.setText("页面正在关闭，等待后台收尾…")
            return
        if self._cleanup_pending:
            self.stats_label.setText("上一个任务清理中，请稍候")
            return
        if self._worker is not None:
            self.stats_label.setText("上一个任务仍在运行或状态待确认")
            return

        self._cleanup_pending = True
        self.log_view.clear()
        self.progress.setValue(0)
        self.start_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)

        worker = None
        try:
            # 保持三参数构造契约以兼容既有 Worker 替身/测试；真实参数在构造后注入。
            worker = ExportWorker(chats, fmts, out_dir)
            worker._factory = self._factory if self._real_mode else None
            worker.date_start = self.start_date.date().toString("yyyy-MM-dd")
            worker.date_end = self.end_date.date().toString("yyyy-MM-dd")
            worker.limit = self.limit_spin.value()
            worker.progress.connect(self._on_progress)
            worker.log.connect(self._on_log)
            worker.finished_ok.connect(self._on_done)
            worker.failed.connect(self._on_failed)
            worker.cancelled.connect(self._on_cancelled)
            worker.finished.connect(self._on_thread_finished)
            worker.started.connect(self._on_worker_started)
        except Exception as exc:
            # 启动前准备失败：可确定线程未启动，安全销毁未启动对象并复位。
            if worker is not None:
                try:
                    worker.deleteLater()
                except RuntimeError:
                    pass
            self._worker = None
            self._worker_meta = None
            self._cleanup_pending = False
            self._restore_buttons()
            self.stats_label.setText(f"启动准备失败: {exc}")
            self._emit_state()
            return

        self._worker = worker
        self._worker_meta = self._new_meta()
        try:
            worker.start()
        except Exception as exc:
            # start() 抛异常：是否启动无法立即确认，进入有界状态确认，保留引用。
            self._handle_start_exception(worker, self._worker_meta, exc)
            return

    def _on_worker_started(self):
        if self._worker_meta is not None:
            self._worker_meta["started"] = True

    def _cancel(self):
        self._cancel_once(self._worker, self._worker_meta)

    def _on_progress(self, cur, total, name):
        self.progress.setMaximum(total)
        self.progress.setValue(cur)
        self.stats_label.setText(f"正在导出: {name} ({cur}/{total})")

    def _on_log(self, msg):
        self.log_view.append(msg)

    def _on_done(self, stats):
        self._last_output_dir = str(stats.get("out_dir") or "")
        self.open_out_btn.setEnabled(bool(self._last_output_dir and os.path.isdir(self._last_output_dir)))
        if self._last_output_dir:
            self.stats_label.setText(
                "完成: %s 个会话, %s 个跳过\n输出: %s" % (
                    stats.get("done", 0), stats.get("skipped", 0), self._last_output_dir))
        else:
            self.stats_label.setText(
                "完成: %s 个会话, %s 个跳过" % (
                    stats.get("done", 0), stats.get("skipped", 0)))
        self._restore_buttons()

    def _on_failed(self, err):
        self.stats_label.setText(f"失败: {err}")
        self._restore_buttons()

    def _on_cancelled(self):
        self.stats_label.setText("已取消")
        self._restore_buttons()

    def _on_thread_finished(self):
        worker = self._worker
        meta = self._worker_meta
        if meta is not None:
            meta["finished"] = True
        # 线程 finished 到达后立即停止该任务的启动确认定时器。
        self._stop_timer(meta, "start_timer")
        if worker is None:
            # 兼容无 Worker 引用的直接槽调用（冻结测试场景）：复位清理标记并上报。
            self._cleanup_pending = False
            self._emit_state()
            return
        self._begin_join(worker, meta)

    def request_close(self):
        # 幂等：重复调用不重复发送 cancel。
        self._pending_close = True
        self._cancel_once(self._worker, self._worker_meta)
        if self._catalog_loader is not None:
            try:
                self._catalog_loader.cancel()
            except RuntimeError:
                pass
        return self.is_background_idle()
