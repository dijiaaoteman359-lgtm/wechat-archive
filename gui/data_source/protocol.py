# -*- coding: utf-8 -*-
"""数据源适配层 Protocol 契约与诊断数据结构（E1 骨架）。

本模块只定义结构契约与不可变诊断统计结构，不实现真实数据库适配器。

运行时关闭能力判断不得使用 ``isinstance(obj, ClosableDataSource)``，
统一由调用方通过 ``getattr(obj, "close", None)`` + ``callable()`` 显式检查。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@runtime_checkable
class ChatDataSource(Protocol):
    """普通会话/消息数据源契约。"""

    def list_message_chats(self) -> list[dict]:
        ...

    def get_messages(
        self,
        user: str,
        limit: int = 20,
        offset: int = 0,
    ) -> list[dict]:
        ...


class ClosableDataSource(Protocol):
    """可选关闭能力契约。

    普通 ``Protocol``，不添加 ``@runtime_checkable``；运行时不得对其使用
    ``isinstance()`` 检查，只能用 ``getattr()`` + ``callable()`` 判断。
    """

    def close(self) -> None:
        ...


class DataSourceFactory(Protocol):
    """数据源工厂契约：每个后台任务独立调用一次 ``create()``。"""

    def create(self) -> ChatDataSource:
        ...


@dataclass(frozen=True)
class ChatListDiagnostics:
    """会话列表规范化过程中记录的五类异常事件统计。

    统计单位为异常事件数；``total`` 为五类字段之和。
    """

    invalid_records: int = 0
    invalid_username: int = 0
    duplicate_username: int = 0
    invalid_name: int = 0
    invalid_message_count: int = 0

    @property
    def total(self) -> int:
        return (
            self.invalid_records
            + self.invalid_username
            + self.duplicate_username
            + self.invalid_name
            + self.invalid_message_count
        )


class DiagnosticChatDataSource(Protocol):
    """可选诊断接口：与普通接口共用同一套规范化实现。"""

    def list_message_chats_with_diagnostics(
        self,
    ) -> tuple[list[dict], ChatListDiagnostics]:
        ...
