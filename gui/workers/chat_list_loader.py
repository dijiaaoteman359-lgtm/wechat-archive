# -*- coding: utf-8 -*-
"""会话列表后台 Loader（E2）。

职责：在独立工作线程内通过 DataSourceFactory 创建数据源、检查接口契约、
优先调用诊断接口（不支持时回退普通接口）、执行 Loader 层防御性校验与统计合并，
最后在 finally 中关闭数据源，收尾完成后再发射业务结果信号。

边界（E2）：
- 数据源实例只在本 Loader 线程内创建、使用、关闭，不通过信号传回主线程。
- 不创建 GUI 控件，不操作 SearchPage。
- 不使用 QThread.terminate()。
- 双 Worker 联合关闭协调属于 E4，本阶段不实现。
"""

import inspect
import threading

from PySide6.QtCore import QThread, Signal

from gui.data_source.protocol import ChatListDiagnostics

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
    # 其他异常（非 AttributeError）不在这里捕获，直接向上传播



class LoaderCancelled(Exception):
    """协作取消专用异常：不视为业务失败，不发射 chats_ready / load_failed。"""


def _is_nonneg_int(value) -> bool:
    """合法 message_count：非负整数，显式排除 bool。"""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _validate_chats(raw_list: list, cancelled_check=None):
    """Loader 层防御性校验与规整。

    返回 (valid_chats, loader_diagnostics)。单条记录异常不拖垮整批。
    ``cancelled_check`` 为协作取消检查点回调，校验过程中周期性调用。
    """
    valid = []
    seen = set()
    counts = {
        "invalid_records": 0,
        "invalid_username": 0,
        "duplicate_username": 0,
        "invalid_name": 0,
        "invalid_message_count": 0,
    }

    for record in raw_list:
        if cancelled_check is not None:
            cancelled_check()

        # 1. 非字典记录
        if not isinstance(record, dict):
            counts["invalid_records"] += 1
            continue

        # 2. username 规范化
        raw_username = record.get("username", _MISSING)
        if isinstance(raw_username, str):
            normalized = raw_username.strip()
            if normalized == "":
                counts["invalid_username"] += 1
                normalized = None
        else:
            counts["invalid_username"] += 1
            normalized = None

        # 3. name 展示名规整
        name_present = "name" in record
        raw_name = record.get("name", _MISSING)
        display = normalized
        if name_present and raw_name is not None:
            if isinstance(raw_name, str):
                if raw_name.strip() != "":
                    display = raw_name
            else:
                counts["invalid_name"] += 1

        # 4. message_count 规整
        raw_count = record.get("message_count", _MISSING)
        if raw_count is _MISSING:
            count = 0
        elif _is_nonneg_int(raw_count):
            count = raw_count
        else:
            counts["invalid_message_count"] += 1
            count = 0

        if normalized is None:
            continue

        if normalized in seen:
            counts["duplicate_username"] += 1
            continue
        seen.add(normalized)

        chat = {"username": normalized, "name": display, "message_count": count}
        if "md5" in record:
            chat["md5"] = record["md5"]
        valid.append(chat)

    loader_diag = ChatListDiagnostics(
        invalid_records=counts["invalid_records"],
        invalid_username=counts["invalid_username"],
        duplicate_username=counts["duplicate_username"],
        invalid_name=counts["invalid_name"],
        invalid_message_count=counts["invalid_message_count"],
    )
    return valid, loader_diag


def _merge_diagnostics(adapter: ChatListDiagnostics,
                       loader: ChatListDiagnostics) -> ChatListDiagnostics:
    """分层合并适配器与 Loader 统计，不重复计数。"""
    return ChatListDiagnostics(
        invalid_records=adapter.invalid_records + loader.invalid_records,
        invalid_username=adapter.invalid_username + loader.invalid_username,
        duplicate_username=adapter.duplicate_username + loader.duplicate_username,
        invalid_name=adapter.invalid_name + loader.invalid_name,
        invalid_message_count=adapter.invalid_message_count + loader.invalid_message_count,
    )


class ChatListLoader(QThread):
    """在后台线程异步加载会话列表。"""

    # 第一参数：规范化有效会话列表；第二参数：诊断结构
    # {"adapter": ChatListDiagnostics, "loader": ChatListDiagnostics, "total_anomalies": int}
    chats_ready = Signal(list, object)
    load_failed = Signal(str)
    log = Signal(str)

    def __init__(self, factory, parent=None):
        super().__init__(parent)
        # 构造函数只保存工厂引用，不调用 create()、不加载列表
        self._factory = factory
        self._cancel = threading.Event()
        # 可测试的内部清理异常记录（log.emit 失败时兜底）
        self._cleanup_errors = []

    # ---- 生命周期辅助 ----
    def cancel(self):
        """请求协作取消；不保证立即中断正在执行的数据源方法。"""
        self._cancel.set()

    def cleanup_errors(self):
        """返回内部记录的清理异常列表（测试可检查）。"""
        return list(self._cleanup_errors)

    def _record_cleanup_error(self, exc):
        self._cleanup_errors.append(exc)

    def _check_cancelled(self):
        if self._cancel.is_set():
            raise LoaderCancelled()

    # ---- 主流程：run() 是数据源生命周期的唯一所有者 ----
    def run(self):
        ds = None
        failed = None
        cancelled = False
        ready_chats = None
        ready_diagnostics = None

        try:
            self._check_cancelled()

            ds = self._create_data_source()

            self._check_cancelled()

            ready_chats, ready_diagnostics = self._load_data_source(ds)

            self._check_cancelled()
        except LoaderCancelled:
            cancelled = True
        except Exception as exc:
            failed = exc
        finally:
            # 无论成功/失败/取消，只要已创建数据源就在本线程内关闭
            if ds is not None:
                self._close_data_source(ds)
                ds = None

        # 清理完成后、发送业务结果信号前，再识别一次取消
        if not cancelled and failed is None and self._cancel.is_set():
            cancelled = True

        if cancelled:
            # 协作取消：不发 chats_ready，也不因取消本身发 load_failed；
            # run() 返回后 QThread.finished 正常发出，供页面清理引用。
            return

        if failed is not None:
            self.load_failed.emit(str(failed))
        else:
            self.chats_ready.emit(ready_chats, ready_diagnostics)

    def _create_data_source(self):
        """工厂检查 + 线程内 create()；成功返回非 None 数据源。"""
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

    def _load_data_source(self, ds):
        """检查已创建数据源的接口契约、读取会话列表、校验并合并诊断。"""
        # 2. 基础接口检查（属性访问本身抛异常即整体失败）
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

        self._check_cancelled()

        # 3. 可选诊断接口检查：区分「确实不存在」「访问异常」「不可调用」
        diag_attr = _MISSING
        try:
            diag_attr = _get_attr_or_missing(ds, "list_message_chats_with_diagnostics")
        except Exception as exc:
            raise RuntimeError(
                "诊断接口属性访问异常：%s: %s" % (type(exc).__name__, exc)
            )

        adapter_diag = None
        if diag_attr is _MISSING:
            # 确实不支持诊断接口 → 回退普通接口，适配器统计为 0
            try:
                raw_chats = list_attr()
            except Exception as exc:
                raise RuntimeError(
                    "普通列表接口调用异常：%s: %s" % (type(exc).__name__, exc)
                )
            self._check_cancelled()
            if not isinstance(raw_chats, list):
                raise RuntimeError("普通列表接口返回值不是 list")
        else:
            if not callable(diag_attr):
                raise RuntimeError("诊断接口存在但不可调用")
            try:
                diag_result = diag_attr()
            except Exception as exc:
                raise RuntimeError(
                    "诊断接口调用异常：%s: %s" % (type(exc).__name__, exc)
                )
            self._check_cancelled()
            if not (isinstance(diag_result, tuple) and len(diag_result) == 2):
                raise RuntimeError("诊断接口返回值不是约定的二元组")
            raw_chats, adapter_diag = diag_result
            if not isinstance(raw_chats, list):
                raise RuntimeError("诊断接口会话列表不是 list")
            self._validate_adapter_diagnostics(adapter_diag)

        # Loader 防御性校验 + 统计合并（校验过程中周期性检查取消）
        valid_chats, loader_diag = _validate_chats(raw_chats, self._check_cancelled)
        if adapter_diag is None:
            adapter_diag = ChatListDiagnostics()
        merged = _merge_diagnostics(adapter_diag, loader_diag)

        diagnostics = {
            "adapter": adapter_diag,
            "loader": loader_diag,
            "total_anomalies": merged.total,
        }
        return valid_chats, diagnostics

    @staticmethod
    def _validate_adapter_diagnostics(diag):
        if not isinstance(diag, ChatListDiagnostics):
            raise RuntimeError("诊断统计对象类型不符合 ChatListDiagnostics 约定")
        fields = (
            "invalid_records", "invalid_username", "duplicate_username",
            "invalid_name", "invalid_message_count",
        )
        for name in fields:
            value = getattr(diag, name, None)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise RuntimeError("诊断统计字段 %s 非法" % name)

    def _close_data_source(self, ds):
        """线程内关闭数据源；清理异常不覆盖原始业务结果。"""
        try:
            try:
                close_method = _get_attr_or_missing(ds, "close")
            except Exception as attr_exc:
                # close 属性访问本身抛异常：按清理异常记录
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
            # 三级兜底：log.emit → 内部记录 → 内部记录自身失败则吞掉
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
