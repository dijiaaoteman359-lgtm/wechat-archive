# -*- coding: utf-8 -*-
"""搜索后台 Worker（E3：DataSourceFactory 工厂注入）。

职责：
- 在自己的 ``QThread.run()`` 内调用 ``factory.create()`` 创建本次搜索专属数据源；
  数据源只在 Worker 线程内创建、使用与关闭，不通过信号回传 GUI 主线程。
- 搜索匹配、分页、消息扫描、日期/类型过滤、结果排序复用 ``search.search_all_chats``，
  不在 Worker 内复制搜索核心算法。
- 构造期只保存参数与取消事件，不 create、不访问数据源、不列表查询、不起线程。

边界：
- 每一个搜索任务独立调用一次 ``create()``；成功/失败/取消均在 ``finally`` 关闭数据源。
- 不使用 ``QThread.terminate()``；不保留旧 db 直连路径，不保留演示搜索路径。
- 双 Worker 联合关闭协调属于 E4，本阶段不实现。
"""

import inspect
import threading

from PySide6.QtCore import QThread, Signal

from search import search_all_chats

_MISSING = object()


def _get_attr_or_missing(obj, name):
    """严格读取属性，区分「确实不存在」与「访问过程抛异常」。

    - 先用 ``inspect.getattr_static`` 静态查找实例 / 类 / 继承链（不触发描述符
      ``__get__``），判断属性或描述符是否存在。
    - 再执行正常 ``getattr`` 读取：成功则返回实际值（包括对象通过
      ``__getattr__`` 动态提供的属性）。
    - 读取抛 ``AttributeError`` 且静态检查已发现属性/描述符：视为属性访问
      异常，向上抛出，不能当作不存在。
    - 读取抛 ``AttributeError`` 且静态检查未发现：视为确实不存在，返回 ``_MISSING``。
    - 读取抛其他异常：无论静态是否存在，一律向上报告属性访问异常。
    """
    static_exists = inspect.getattr_static(obj, name, _MISSING) is not _MISSING
    try:
        return getattr(obj, name)
    except AttributeError:
        if static_exists:
            raise
        return _MISSING


class WorkerCancelled(Exception):
    """协作取消专用异常：不视为业务失败，不发射 finished_ok / failed。"""


class SearchWorker(QThread):
    """单次搜索后台任务。"""

    progress = Signal(int, int)
    log = Signal(str)
    result_ready = Signal(list)
    finished_ok = Signal(dict)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, keyword, chats, date_start=None, date_end=None,
                 data_source_factory=None, parent=None):
        super().__init__(parent)
        # 构造函数只保存参数与取消事件；不调用 create()、不创建数据源、
        # 不访问数据库、不列表查询、不起后台线程。
        self.keyword = keyword
        # None 表示全部会话；否则为 [{"username": ..., "name": ...}]，
        # username 为稳定搜索标识，name 仅作显示信息。
        self.chats = chats
        self.date_start = date_start  # "YYYY-MM-DD"
        self.date_end = date_end      # "YYYY-MM-DD"
        self._factory = data_source_factory
        self._cancel = threading.Event()
        # 可测试的内部清理异常记录（log.emit 失败时兜底）
        self._cleanup_errors = []

    # ---- 生命周期辅助 ----
    def cancel(self):
        """请求协作取消；不保证立即中断正在执行的单次数据源调用。"""
        self._cancel.set()

    def cleanup_errors(self):
        """返回内部记录的清理异常列表（测试可检查）。"""
        return list(self._cleanup_errors)

    def _record_cleanup_error(self, exc):
        self._cleanup_errors.append(exc)

    def _check_cancelled(self):
        if self._cancel.is_set():
            raise WorkerCancelled()

    def _create_data_source(self):
        """工厂检查 + 线程内 ``create()``；成功返回非 None 数据源。"""
        if self._factory is None:
            raise RuntimeError("工厂为空，无法创建数据源")
        try:
            create_attr = _get_attr_or_missing(self._factory, "create")
        except Exception as exc:
            raise RuntimeError(
                "工厂 create 属性访问异常：%s: %s" % (type(exc).__name__, exc)
            )
        if create_attr is _MISSING or create_attr is None or not callable(create_attr):
            raise RuntimeError("工厂 create 属性缺失或不可调用")

        ds = create_attr()
        if ds is None:
            raise RuntimeError("create() 返回 None")
        return ds

    def _validate_data_source(self, ds):
        """检查已创建数据源的基础接口契约；属性访问异常不归类为缺失。"""
        try:
            list_attr = _get_attr_or_missing(ds, "list_message_chats")
        except Exception as exc:
            raise RuntimeError(
                "list_message_chats 属性访问异常：%s: %s" % (type(exc).__name__, exc)
            )
        if list_attr is _MISSING or list_attr is None or not callable(list_attr):
            raise RuntimeError("数据源缺少可调用的 list_message_chats")
        try:
            get_messages_attr = _get_attr_or_missing(ds, "get_messages")
        except Exception as exc:
            raise RuntimeError(
                "get_messages 属性访问异常：%s: %s" % (type(exc).__name__, exc)
            )
        if get_messages_attr is _MISSING or get_messages_attr is None or not callable(get_messages_attr):
            raise RuntimeError("数据源缺少可调用的 get_messages")

    def _close_data_source(self, ds):
        """线程内关闭数据源；清理异常不覆盖原始业务结果。"""
        try:
            try:
                close_method = _get_attr_or_missing(ds, "close")
            except Exception as attr_exc:
                raise TypeError(
                    "close 属性访问异常：%s: %s"
                    % (type(attr_exc).__name__, attr_exc)
                )
            if close_method is _MISSING:
                # close 属性不存在：只释放引用，不记录契约异常
                return
            if not callable(close_method):
                raise TypeError("close 属性存在但不可调用")
            close_method()
        except Exception as cleanup_exc:
            # 三级兜底：log.emit → 内部记录 → 内部记录自身失败则吞掉，不递归
            try:
                self.log.emit(
                    "数据源清理异常：close() 处理失败，%s: %s"
                    % (type(cleanup_exc).__name__, cleanup_exc)
                )
            except Exception:
                try:
                    self._record_cleanup_error(cleanup_exc)
                except Exception:
                    pass

    # ---- 主流程：run() 是数据源生命周期的唯一所有者 ----
    def run(self):
        ds = None
        failed = None
        cancelled = False
        results = None
        stats = None
        known_total = None
        final_progress = None

        try:
            # 检查点 1：run 开始
            self._check_cancelled()

            kw = (self.keyword or "").strip()
            if not kw:
                # 输入校验错误：不 create、不建数据源、不调搜索服务、不发进度/结果；
                # 保存统一失败状态，经 finally 后由统一终态分发位置发出一次 failed。
                failed = "empty keyword"
            else:
                # 检查点 2：create 前
                self._check_cancelled()
                ds = self._create_data_source()

                # 检查点 3：create 返回后
                self._check_cancelled()
                self._validate_data_source(ds)

                # 检查点 4：基础接口检查后
                self._check_cancelled()

                if self.chats is not None:
                    known_total = len(self.chats)
                    self.progress.emit(0, known_total)
                else:
                    # 全部会话：总数由服务层发现，Worker 不额外查询列表
                    self.progress.emit(0, 0)

                # 检查点 5：调用搜索服务前
                self._check_cancelled()
                result = search_all_chats(
                    ds, kw, chats=self.chats,
                    start=self.date_start, end=self.date_end,
                    msg_type=None, cancel_event=self._cancel)

                results = result.get("results") or []

                # 检查点 6：搜索服务返回后
                self._check_cancelled()

                if result.get("cancelled"):
                    cancelled = True
                else:
                    if known_total is not None:
                        final_progress = (known_total, known_total)
                    stats = {
                        "matched": result["matched"],
                        "scanned": result["scanned"],
                        "elapsed": result.get("elapsed", 0),
                    }
                    if result.get("partial"):
                        failed_chats = result.get("failed_chats", [])
                        stats["partial"] = True
                        stats["failed_chats"] = failed_chats
        except WorkerCancelled:
            cancelled = True
        except Exception as exc:
            failed = exc
        finally:
            # 无论成功/失败/取消，只要已创建数据源就在本线程内关闭，最多一次
            if ds is not None:
                self._close_data_source(ds)
                ds = None

        # 检查点 7：终态业务信号发射前，再识别一次取消
        if not cancelled and failed is None and self._cancel.is_set():
            cancelled = True

        # 清理完成后再发终态业务信号；数据源实例不通过信号传回主线程
        if cancelled:
            if results:
                self.result_ready.emit(results)
            self.log.emit("搜索已取消")
            self.cancelled.emit()
            return

        if failed is not None:
            self.failed.emit(str(failed))
            return

        if final_progress is not None:
            self.progress.emit(*final_progress)
        if results:
            self.result_ready.emit(results)
        if stats and stats.get("partial"):
            failed_chats = stats.get("failed_chats", [])
            self.log.emit("部分会话读取失败: %s" % ", ".join(failed_chats))
        self.finished_ok.emit(stats)
