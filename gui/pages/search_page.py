# -*- coding: utf-8 -*-
"""聊天搜索页面（E3：工厂注入，SearchWorker 后台线程内创建数据源；E4：双任务关闭协调）。

边界：
- 会话列表由 ChatListLoader 在后台线程通过 DataSourceFactory 异步加载；
  GUI 主线程不调用 factory.create()，不直接访问数据源列表接口。
- SearchPage 只持有 DataSourceFactory，不直接创建数据源；工厂注入 SearchWorker，
  由 Worker 在自己的后台线程内 create/使用/关闭数据源。
- 指定会话按 username 作为稳定标识，经 ``_chat_map`` 取显示名，传
  ``[{"username": ..., "name": ...}]``；不按显示名反查，不重新列表查询。
- E4：Loader 与 SearchWorker 的启动确认、join 确认、空闲上报均由本页面管理；
  页面不自行关闭窗口，完成后发 ``background_state_changed`` 交 MainWindow 统一评估。
"""
import os
import time
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QProgressBar, QTableWidget, QTableWidgetItem, QDateEdit, QGroupBox,
    QFormLayout, QHeaderView, QComboBox, QFrame,
    QAbstractSpinBox,
)
from PySide6.QtCore import Qt, QDate, QTimer, Signal

from gui.workers.search_worker import SearchWorker
from gui.workers.chat_list_loader import ChatListLoader


# 页面状态（基线 8.1）
CONFIG_ERROR = "CONFIG_ERROR"
INIT = "INIT"
LOADING_CHATS = "LOADING_CHATS"
READY = "READY"
READY_WITH_ANOMALIES = "READY_WITH_ANOMALIES"
EMPTY_CHATS = "EMPTY_CHATS"
LOAD_FAILED = "LOAD_FAILED"
SEARCHING = "SEARCHING"
CANCELING = "CANCELING"
SEARCH_DONE = "SEARCH_DONE"
SEARCH_PARTIAL = "SEARCH_PARTIAL"
SEARCH_FAILED = "SEARCH_FAILED"
CANCELLED = "CANCELLED"
CLOSING = "CLOSING"

# E4：启动状态确认与 join 确认窗口（毫秒），非阻塞 QTimer 轮询。
START_CONFIRM_MS = 2000
START_POLL_MS = 50
START_UNKNOWN_POLL_MS = 200
JOIN_CONFIRM_MS = 2000
JOIN_POLL_MS = 10
JOIN_UNKNOWN_POLL_MS = 200


class SearchPage(QWidget):
    """聊天搜索页面。"""

    # 页面后台状态发生变化时通知 MainWindow 统一重新评估关闭。
    background_state_changed = Signal()

    def __init__(self, parent=None, data_source_factory=None):
        super().__init__(parent)
        # 页面只持有工厂，不直接 create()；旧的直接 db 注入路径已在 E3 移除
        self._factory = data_source_factory

        self._worker = None
        self._worker_meta = None
        self._loader = None
        self._loader_meta = None
        self._pending_close = False
        self._cleanup_pending = False
        self._loader_pending_close = False
        self._loader_result = None

        self._results = []
        self._last_keyword = ""
        self._last_stats = {"matched": 0, "scanned": 0}

        # 会话下拉映射：username -> 展示名
        self._chat_map = {}
        self._state = INIT
        self._adapter_anomalies = 0
        self._loader_anomalies = 0
        self._total_anomalies = 0

        self._build()

        if not self._factory_valid(self._factory):
            self._enter_config_error()
        else:
            self._start_loader()

    # ---- E4：后台记录元数据（Loader / Worker 各一份）----
    @staticmethod
    def _new_meta():
        return {
            "started": False,
            "finished": False,
            "join_confirmed": False,
            "start_state": "accepted",
            "cancel_sent": False,
            "start_deadline": 0.0,
            "join_deadline": 0.0,
            "start_timer": None,
            "join_timer": None,
        }

    def _record(self, kind):
        if kind == "worker":
            return self._worker, self._worker_meta
        return self._loader, self._loader_meta

    def _set_record(self, kind, thread, meta):
        if kind == "worker":
            self._worker = thread
            self._worker_meta = meta
        else:
            self._loader = thread
            self._loader_meta = meta

    @staticmethod
    def _thread_state(thread):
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
        # 第一优先级：已完成优先于运行态判断。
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
        return "unknown"

    def _record_matches(self, kind, thread, meta):
        cur_thread, cur_meta = self._record(kind)
        return cur_thread is thread and cur_meta is meta

    def _meta_busy(self, meta):
        if meta is None:
            return False
        if meta["start_state"] in ("accepted", "running", "finished", "unknown"):
            return True
        if not meta["join_confirmed"]:
            return True
        return False

    def _emit_state(self):
        self.background_state_changed.emit()

    # ---- 定时器 ----
    def _start_timer(self, kind, thread, meta, key, interval_ms, slot):
        self._stop_timer(meta, key)
        timer = QTimer(self)
        timer.setInterval(interval_ms)
        timer.timeout.connect(lambda: slot(kind, thread, meta))
        timer.start()
        meta[key] = timer

    @staticmethod
    def _stop_timer(meta, key):
        timer = meta.get(key) if meta is not None else None
        if timer is not None:
            timer.stop()
            timer.deleteLater()
            meta[key] = None

    def _handle_start_exception(self, kind, thread, meta, exc):
        meta["start_state"] = "pending"
        meta["start_deadline"] = time.monotonic() + START_CONFIRM_MS / 1000.0
        self.stats_label.setText("任务启动异常，正在确认线程状态…")
        self._start_timer(kind, thread, meta, "start_timer", START_POLL_MS,
                           self._start_confirm_tick)

    def _start_confirm_tick(self, kind, thread, meta):
        if not self._record_matches(kind, thread, meta):
            # 过期回调：任务已被后续流程替换，停止本定时器，不操作新任务。
            self._stop_timer(meta, "start_timer")
            return
        st = self._thread_state(thread)
        state = self._classify_start(meta, st)
        now = time.monotonic()

        if state == "finished":
            self._stop_timer(meta, "start_timer")
            meta["start_state"] = "finished"
            self._begin_join(kind, thread, meta)
            return
        if state == "running":
            self._stop_timer(meta, "start_timer")
            meta["start_state"] = "running"
            self._cancel_once(kind)
            return
        if state == "never_started":
            # 确认期限内即使出现未启动组合证据，也继续轮询，避免销毁尚未完成启动的线程。
            if now < meta["start_deadline"]:
                return
            self._stop_timer(meta, "start_timer")
            self._discard_unstarted(kind, thread, meta)
            return

        if now < meta["start_deadline"]:
            return
        meta["start_state"] = "unknown"
        self._cancel_once(kind)
        self.stats_label.setText("任务启动状态不明，已保留线程引用，等待状态确认…")
        self._start_timer(kind, thread, meta, "start_timer", START_UNKNOWN_POLL_MS,
                          self._start_confirm_tick)
        self._emit_state()

    def _discard_unstarted(self, kind, thread, meta):
        self._stop_timer(meta, "start_timer")
        self._stop_timer(meta, "join_timer")
        if thread is not None:
            try:
                thread.deleteLater()
            except RuntimeError:
                pass
        self._set_record(kind, None, None)
        if kind == "worker":
            self._cleanup_pending = False
            self.search_btn.setEnabled(True)
            self.cancel_btn.setEnabled(False)
            self.export_btn.setEnabled(False)
            if not self._pending_close:
                self._state = SEARCH_FAILED
        else:
            # Loader 未启动清理后必须关闭其 pending-close 标记，避免页面永久非空闲。
            self._loader_pending_close = False
            self.search_btn.setEnabled(False)
            self.cancel_btn.setEnabled(False)
            self.export_btn.setEnabled(False)
            if not self._pending_close:
                self._state = LOAD_FAILED
        self.stats_label.setText("任务未启动：启动失败")
        self._emit_state()

    # ---- join 确认 ----
    def _begin_join(self, kind, thread, meta):
        # 进入 Join 流程先幂等停止该任务的启动确认定时器。
        self._stop_timer(meta, "start_timer")
        if thread is None:
            self._finish_cleanup(kind, thread, meta)
            return
        if meta is None:
            # 即使缺少元数据，也必须先 wait(0) 确认；建立安全内部记录，不伪造 join_confirmed。
            meta = self._new_meta()
            self._set_record(kind, thread, meta)
        try:
            ok = thread.wait(0)
        except Exception:
            ok = False
        if ok:
            meta["join_confirmed"] = True
            self._finish_cleanup(kind, thread, meta)
            return
        meta["join_deadline"] = time.monotonic() + JOIN_CONFIRM_MS / 1000.0
        self._start_timer(kind, thread, meta, "join_timer", JOIN_POLL_MS,
                          self._join_tick)

    def _join_tick(self, kind, thread, meta):
        if not self._record_matches(kind, thread, meta):
            self._stop_timer(meta, "join_timer")
            return
        try:
            ok = thread.wait(0)
        except Exception:
            ok = False
        if ok:
            self._stop_timer(meta, "join_timer")
            meta["join_confirmed"] = True
            self._finish_cleanup(kind, thread, meta)
            return
        now = time.monotonic()
        if now < meta["join_deadline"]:
            return
        self._start_timer(kind, thread, meta, "join_timer", JOIN_UNKNOWN_POLL_MS,
                          self._join_tick)
        self._emit_state()

    def _finish_cleanup(self, kind, thread, meta):
        # 最终清理前停止本任务的启动定时器与 Join 定时器。
        self._stop_timer(meta, "start_timer")
        self._stop_timer(meta, "join_timer")
        if thread is not None:
            try:
                thread.deleteLater()
            except RuntimeError:
                pass
        self._set_record(kind, None, None)
        if kind == "worker":
            self._cleanup_pending = False
            # 页面整体关闭标记不由单个 Worker 清理复位。
        else:
            self._loader_pending_close = False
            if self._state == LOADING_CHATS and self._loader_result is None and not self._pending_close:
                self._state = LOAD_FAILED
                self.stats_label.setText("会话列表加载已取消或未返回结果")
                self.search_btn.setEnabled(False)
                self.cancel_btn.setEnabled(False)
                self.export_btn.setEnabled(False)
                self.reload_btn.setEnabled(True)
        self._emit_state()

    def _cancel_once(self, kind):
        thread, meta = self._record(kind)
        if thread is None:
            return
        if meta is not None and meta["cancel_sent"]:
            return
        try:
            # 协作取消只是置位取消事件；即使状态属性不可靠（状态不明）也发送一次。
            thread.cancel()
            if meta is not None:
                meta["cancel_sent"] = True
        except RuntimeError:
            pass

    # ---- 工厂有效性检查（主线程，不调用 create() 探测）----
    @staticmethod
    def _factory_valid(factory) -> bool:
        if factory is None:
            return False
        try:
            create_attr = getattr(factory, "create", None)
        except Exception:
            return False
        return callable(create_attr)

    def _build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 34, 40, 30)
        layout.setSpacing(10)

        eyebrow = QLabel("ARCHIVE  /  RETRIEVE")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("聊天搜索")
        title.setObjectName("pageTitle")
        subtitle = QLabel("按关键词、会话与日期范围检索本地聊天记录；结果可导出为 HTML。")
        subtitle.setObjectName("pageSubtitle")
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(4)

        cond_card = QFrame()
        cond_card.setObjectName("panel")
        cond_layout = QVBoxLayout(cond_card)
        cond_layout.setContentsMargins(18, 16, 18, 16)
        cond_layout.setSpacing(10)
        form = QFormLayout()
        form.setSpacing(10)
        self.kw_edit = QLineEdit()
        self.kw_edit.setPlaceholderText("输入关键词，例如：会议、地址、文件名")
        form.addRow("关键词", self.kw_edit)

        chat_row = QHBoxLayout()
        self.chat_combo = QComboBox()
        self.chat_combo.addItem("全部会话", None)
        self.reload_btn = QPushButton("刷新会话")
        self.reload_btn.setObjectName("secondaryButton")
        self.reload_btn.clicked.connect(self.reload_chats)
        chat_row.addWidget(self.chat_combo, 1)
        chat_row.addWidget(self.reload_btn)
        form.addRow("会话范围", chat_row)

        date_row = QHBoxLayout()
        self.start_date = QDateEdit()
        self.start_date.setCalendarPopup(True)
        self.start_date.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.start_date.setDisplayFormat("yyyy-MM-dd")
        self.start_date.setDate(QDate.currentDate().addYears(-5))
        self.end_date = QDateEdit()
        self.end_date.setCalendarPopup(True)
        self.end_date.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.end_date.setDisplayFormat("yyyy-MM-dd")
        self.end_date.setDate(QDate.currentDate())
        date_row.addWidget(self.start_date)
        date_row.addWidget(QLabel("至"))
        date_row.addWidget(self.end_date)
        date_row.addStretch()
        form.addRow("日期范围", date_row)
        cond_layout.addLayout(form)

        btn = QHBoxLayout()
        btn.setSpacing(8)
        self.search_btn = QPushButton("开始搜索")
        self.search_btn.setObjectName("primaryButton")
        self.search_btn.clicked.connect(self._start)
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setObjectName("dangerButton")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel)
        self.export_btn = QPushButton("导出 HTML")
        self.export_btn.setObjectName("secondaryButton")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self._export)
        btn.addWidget(self.search_btn)
        btn.addWidget(self.cancel_btn)
        btn.addWidget(self.export_btn)
        btn.addStretch()
        cond_layout.addLayout(btn)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        cond_layout.addWidget(self.progress)
        self.stats_label = QLabel("就绪")
        self.stats_label.setObjectName("muted")
        self.stats_label.setWordWrap(True)
        cond_layout.addWidget(self.stats_label)
        layout.addWidget(cond_card)

        result_card = QFrame()
        result_card.setObjectName("panel")
        result_layout = QVBoxLayout(result_card)
        result_layout.setContentsMargins(18, 16, 18, 16)
        result_layout.setSpacing(8)
        result_head = QHBoxLayout()
        result_title = QLabel("搜索结果")
        result_title.setObjectName("sectionTitle")
        result_head.addWidget(result_title)
        result_head.addStretch()
        result_layout.addLayout(result_head)
        self.table = QTableWidget(0, 5)
        self.table.setObjectName("resultTable")
        self.table.setHorizontalHeaderLabels(["会话", "发送者", "时间", "类型", "内容"])
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        result_layout.addWidget(self.table, 1)
        layout.addWidget(result_card, 1)

    # ---- 配置错误 ----
    def _enter_config_error(self):
        self._state = CONFIG_ERROR
        self.stats_label.setText("配置错误：未注入有效数据源工厂，会话列表不可用")
        self.search_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.reload_btn.setEnabled(True)
        self.chat_combo.setEnabled(False)

    # ---- Loader 接线 ----
    def _start_loader(self):
        if self._pending_close:
            self.stats_label.setText("页面正在关闭，等待后台收尾…")
            return
        self._state = LOADING_CHATS
        self._loader_result = None
        self.stats_label.setText("正在加载会话列表...")
        self.search_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.reload_btn.setEnabled(False)
        self.chat_combo.setEnabled(False)

        loader = None
        try:
            loader = ChatListLoader(self._factory, parent=self)
            loader.chats_ready.connect(self._on_chats_ready)
            loader.load_failed.connect(self._on_load_failed)
            loader.log.connect(lambda _m: None)
            loader.finished.connect(self._on_loader_finished)
            loader.started.connect(self._on_loader_started)
        except Exception as exc:
            if loader is not None:
                try:
                    loader.deleteLater()
                except RuntimeError:
                    pass
            self._loader = None
            self._loader_meta = None
            self._state = LOAD_FAILED
            self.stats_label.setText(f"会话列表启动准备失败: {exc}")
            self._emit_state()
            return

        self._loader = loader
        self._loader_meta = self._new_meta()
        try:
            loader.start()
        except Exception as exc:
            self._handle_start_exception("loader", loader, self._loader_meta, exc)

    def _on_loader_started(self):
        if self._loader_meta is not None:
            self._loader_meta["started"] = True

    def _on_chats_ready(self, chats, diagnostics):
        self._loader_result = "ready"
        adapter = diagnostics.get("adapter")
        loader = diagnostics.get("loader")
        self._adapter_anomalies = getattr(adapter, "total", 0)
        self._loader_anomalies = getattr(loader, "total", 0)
        self._total_anomalies = diagnostics.get("total_anomalies", 0)
        self.reload_btn.setEnabled(True)
        self.chat_combo.setEnabled(True)

        self.chat_combo.clear()
        self.chat_combo.addItem("全部会话", None)
        self._chat_map = {}
        for chat in chats:
            username = chat["username"]
            display = chat["name"]
            self._chat_map[username] = display
            self.chat_combo.addItem(display, username)

        if self._pending_close:
            # 关闭流程中：结果与映射可更新，但不得覆盖 CLOSING 页面状态。
            return

        if not chats:
            self._state = EMPTY_CHATS
            self.stats_label.setText("加载完成但无有效会话")
            self.search_btn.setEnabled(False)
            self.cancel_btn.setEnabled(False)
            self.export_btn.setEnabled(False)
        elif self._total_anomalies > 0:
            self._state = READY_WITH_ANOMALIES
            self.stats_label.setText(
                "加载完成；异常事件合计 %d（适配器 %d / Loader %d）"
                % (self._total_anomalies, self._adapter_anomalies,
                   self._loader_anomalies)
            )
            self.search_btn.setEnabled(True)
            self.export_btn.setEnabled(False)
        else:
            self._state = READY
            self.stats_label.setText("就绪")
            self.search_btn.setEnabled(True)
            self.export_btn.setEnabled(False)

    def _on_load_failed(self, err):
        self._loader_result = "failed"
        self.chat_combo.clear()
        self.chat_combo.addItem("全部会话", None)
        self._chat_map = {}
        self.reload_btn.setEnabled(True)
        self.chat_combo.setEnabled(False)
        self.stats_label.setText("会话列表加载失败: %s" % err)
        if self._pending_close:
            # 关闭流程中保留 CLOSING，不回退到 LOAD_FAILED。
            return
        self._state = LOAD_FAILED
        self.search_btn.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        self.export_btn.setEnabled(False)

    def _on_loader_finished(self):
        thread, meta = self._record("loader")
        if meta is not None:
            meta["finished"] = True
        self._stop_timer(meta, "start_timer")
        self._begin_join("loader", thread, meta)

    def reload_chats(self):
        """设置变更或用户手动刷新时重新加载会话列表。"""
        if not self._factory_valid(self._factory):
            self._enter_config_error()
            return
        if self._pending_close:
            self.stats_label.setText("页面正在关闭，暂不能刷新")
            return
        if self._loader is not None or self._worker is not None:
            self.stats_label.setText("当前有后台任务，暂不能刷新会话")
            return
        if self._cleanup_pending:
            self.stats_label.setText("上一个任务清理中，暂不能刷新会话")
            return
        self._chat_map = {}
        self.chat_combo.clear()
        self.chat_combo.addItem("全部会话", None)
        self._state = INIT
        self._loader_result = None
        self._start_loader()

    # ---- 搜索（E3：工厂注入 Worker，数据源在 Worker 线程内创建）----
    def _start(self):
        kw = self.kw_edit.text().strip()
        if not kw:
            self.stats_label.setText("请输入关键词")
            return
        if self.start_date.date() > self.end_date.date():
            self.stats_label.setText("开始日期不能晚于结束日期")
            return
        if self._state == CONFIG_ERROR:
            self.stats_label.setText("配置错误：不可用")
            return
        if self._pending_close:
            self.stats_label.setText("页面正在关闭，等待后台收尾…")
            return
        # 防御性检查：Loader 仍活动时不允许启动 SearchWorker。
        if self._loader is not None:
            self.stats_label.setText("会话列表加载中，请稍候")
            return
        if self._cleanup_pending:
            self.stats_label.setText("上一次搜索清理中")
            return
        if self._worker is not None:
            self.stats_label.setText("上一次搜索仍在运行或状态待确认")
            return

        d_start = self.start_date.date().toString("yyyy-MM-dd")
        d_end = self.end_date.date().toString("yyyy-MM-dd")

        chat_username = self.chat_combo.currentData()
        if chat_username is None:
            # 全部会话：chats=None，由服务层自行获取会话列表，不提前查询
            chats = None
        else:
            # 指定会话：username 为稳定标识，name 仅作显示信息；不按显示名反查
            display = self._chat_map.get(chat_username) or chat_username
            chats = [{"username": chat_username, "name": display}]

        self._last_keyword = kw

        self._cleanup_pending = True
        self._state = SEARCHING
        self.table.setRowCount(0)
        self._results = []
        self._last_stats = {"matched": 0, "scanned": 0}
        self.progress.setValue(0)
        self.search_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.export_btn.setEnabled(False)

        worker = None
        try:
            worker = SearchWorker(
                kw, chats, date_start=d_start, date_end=d_end,
                data_source_factory=self._factory)
            worker.progress.connect(self._on_progress)
            worker.log.connect(lambda m: None)
            worker.result_ready.connect(self._on_results)
            worker.finished_ok.connect(self._on_done)
            worker.failed.connect(self._on_failed)
            worker.cancelled.connect(self._on_cancelled)
            worker.finished.connect(self._on_thread_finished)
            worker.started.connect(self._on_worker_started)
        except Exception as exc:
            if worker is not None:
                try:
                    worker.deleteLater()
                except RuntimeError:
                    pass
            self._worker = None
            self._worker_meta = None
            self._cleanup_pending = False
            self.search_btn.setEnabled(True)
            self.cancel_btn.setEnabled(False)
            self.export_btn.setEnabled(False)
            self._state = SEARCH_FAILED
            self.stats_label.setText(f"搜索启动准备失败: {exc}")
            self._emit_state()
            return

        self._worker = worker
        self._worker_meta = self._new_meta()
        try:
            worker.start()
        except Exception as exc:
            self._handle_start_exception("worker", worker, self._worker_meta, exc)

    def _on_worker_started(self):
        if self._worker_meta is not None:
            self._worker_meta["started"] = True

    def _cancel(self):
        self._cancel_once("worker")

    def _on_progress(self, cur, total):
        if total <= 0:
            # 进度未知（全部会话，总数由服务层发现）：进入不确定进度态，不显示 0%、不除零
            self.progress.setRange(0, 0)
            return
        self.progress.setRange(0, total)
        self.progress.setValue(min(cur, total))

    def _on_results(self, results):
        import datetime as _dt
        self._results = results
        self.table.setRowCount(len(results))
        for i, r in enumerate(results):
            t = r["time"]
            tstr = ""
            if isinstance(t, (int, float)):
                tstr = _dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")
            self.table.setItem(i, 0, QTableWidgetItem(r["chat"]))
            self.table.setItem(i, 1, QTableWidgetItem(r["sender"]))
            self.table.setItem(i, 2, QTableWidgetItem(tstr))
            self.table.setItem(i, 3, QTableWidgetItem(r["type"]))
            self.table.setItem(i, 4, QTableWidgetItem(r["content"]))

    def _reset_progress(self):
        self.progress.setRange(0, 100)
        self.progress.setValue(0)

    def _on_done(self, stats):
        self._last_stats = stats
        text = f"命中 {stats['matched']} 条，扫描 {stats['scanned']} 条"
        if stats.get("partial"):
            failed = stats.get("failed_chats", [])
            text += "；部分会话读取失败: %s" % (", ".join(failed) if failed else "未知")
        self.stats_label.setText(text)
        self._reset_progress()
        if self._pending_close:
            # 关闭流程中保留 CLOSING；统计与提示可更新，不回退到完成态。
            return
        self._state = SEARCH_DONE if not stats.get("partial") else SEARCH_PARTIAL
        self.search_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.export_btn.setEnabled(stats["matched"] > 0)

    def _on_failed(self, err):
        self.stats_label.setText(f"失败: {err}")
        self._reset_progress()
        if self._pending_close:
            return
        self._state = SEARCH_FAILED
        self.search_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)

    def _on_cancelled(self):
        self.stats_label.setText("已取消")
        self._reset_progress()
        if self._pending_close:
            return
        self._state = CANCELLED
        self.search_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)

    def _on_thread_finished(self):
        thread, meta = self._record("worker")
        if meta is not None:
            meta["finished"] = True
        self._stop_timer(meta, "start_timer")
        self._begin_join("worker", thread, meta)

    # ---- 页面空闲查询与关闭请求 ----
    def is_background_idle(self):
        if self._worker is not None or self._loader is not None:
            return False
        if self._cleanup_pending or self._loader_pending_close:
            return False
        if self._meta_busy(self._worker_meta) or self._meta_busy(self._loader_meta):
            return False
        return True

    def request_close(self):
        # 幂等：Loader 与 Worker 都请求一次取消，不因其一活动而漏掉另一个。
        self._pending_close = True
        if self._loader is not None or self._meta_busy(self._loader_meta):
            self._loader_pending_close = True
        else:
            self._loader_pending_close = False
        self._cancel_once("loader")
        self._cancel_once("worker")
        if not self.is_background_idle():
            # 关闭请求发生后保持 CLOSING，直到线程结束、join 成功、引用清理完毕。
            self._state = CLOSING
        return self.is_background_idle()

    def _export(self):
        if not self._results:
            return
        from search import render_search_html
        from gui.config import get_output_dir
        base = get_output_dir() or os.environ.get("TEMP", ".")
        os.makedirs(base, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        out = os.path.join(base, "搜索结果_%s.html" % stamp)
        render_search_html({"results": self._results, "matched": len(self._results),
                            "scanned": self._last_stats["scanned"], "elapsed": 0},
                           self._last_keyword, out)
        self.stats_label.setText("已导出: %s" % out)
        if not os.environ.get("GUI_TEST_MODE"):
            try:
                os.startfile(out)
            except OSError:
                pass
