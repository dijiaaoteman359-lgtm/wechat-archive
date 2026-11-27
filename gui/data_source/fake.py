# -*- coding: utf-8 -*-
"""E1 Fake 数据源与工厂骨架（纯内存，不接真实 WeChatDB）。

普通接口 ``list_message_chats()`` 与诊断接口
``list_message_chats_with_diagnostics()`` 共用同一个内部规范化实现
``_normalize_chat_list``，两种接口返回的有效会话集合必须一致。
"""
from __future__ import annotations

import copy

from .protocol import ChatListDiagnostics

_MISSING = object()


def _is_nonneg_int(value) -> bool:
    """message_count 合法值：非负整数，且排除 ``bool``。"""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _normalize_chat_list(raw_records):
    """共用规范化实现，返回 (有效会话列表, ChatListDiagnostics)。

    统计口径严格遵循基线 2.3.1：
    - 非字典元素只计 ``invalid_records``；
    - username 缺失/非字符串/空白计 ``invalid_username``；
    - 规范化后重复计 ``duplicate_username``，不再重复计入 ``invalid_username``；
    - name 为 None、缺失、空字符串或纯空白字符串属于允许缺省，不计 ``invalid_name``，
      其余非字符串值计 ``invalid_name``；
    - message_count 缺失补 0 不计异常；非法值（含 bool、负数、其他类型）规整为 0 并计数；
    - 同一条记录的多个字段异常分别计入对应分类；重复记录的其余字段异常仍独立计数。
    """
    valid = []
    seen = set()
    invalid_records = 0
    invalid_username = 0
    duplicate_username = 0
    invalid_name = 0
    invalid_message_count = 0

    for record in raw_records:
        if not isinstance(record, dict):
            invalid_records += 1
            continue

        raw_username = record.get("username", _MISSING)
        if isinstance(raw_username, str):
            normalized = raw_username.strip()
            if normalized == "":
                invalid_username += 1
                normalized = None
        else:
            invalid_username += 1
            normalized = None

        # name 异常判定独立于 username 是否有效
        name_present = "name" in record
        raw_name = record.get("name", _MISSING)
        display = normalized
        if name_present and raw_name is not None:
            if isinstance(raw_name, str):
                if raw_name.strip() != "":
                    display = raw_name
            else:
                invalid_name += 1

        # message_count 异常判定
        raw_count = record.get("message_count", _MISSING)
        if raw_count is _MISSING:
            count = 0
        elif _is_nonneg_int(raw_count):
            count = raw_count
        else:
            invalid_message_count += 1
            count = 0

        if normalized is None:
            continue
        if normalized in seen:
            duplicate_username += 1
            continue
        seen.add(normalized)

        chat = {"username": normalized, "name": display, "message_count": count}
        if "md5" in record:
            chat["md5"] = record["md5"]
        valid.append(chat)

    diagnostics = ChatListDiagnostics(
        invalid_records=invalid_records,
        invalid_username=invalid_username,
        duplicate_username=duplicate_username,
        invalid_name=invalid_name,
        invalid_message_count=invalid_message_count,
    )
    return valid, diagnostics


class FakeChatDataSource:
    """纯内存 Fake 数据源。

    构造后内部状态不可变；不持有数据库连接、文件句柄、网络连接等外部资源；
    所有方法为只读并返回防御性深拷贝；不依赖特定 Qt 线程或 Python 线程。
    仅用于测试与演示，不代表真实 WeChatDB 行为。
    """

    def __init__(self, raw_chats=None, messages=None):
        seed_chats = copy.deepcopy(list(raw_chats or []))
        chats, diagnostics = _normalize_chat_list(seed_chats)
        self._chats = tuple(chats)
        self._diagnostics = diagnostics
        self._messages = {
            str(username): tuple(copy.deepcopy(list(msgs)))
            for username, msgs in (messages or {}).items()
        }

    def list_message_chats(self) -> list[dict]:
        return copy.deepcopy(list(self._chats))

    def list_message_chats_with_diagnostics(
        self,
    ) -> tuple[list[dict], ChatListDiagnostics]:
        return copy.deepcopy(list(self._chats)), self._diagnostics

    def get_messages(self, user: str, limit: int = 20, offset: int = 0) -> list[dict]:
        page = self._messages.get(user)
        if page is None:
            raise OSError(f"unknown user: {user}")
        sliced = list(page[offset:offset + limit])
        return [copy.deepcopy(message) for message in sliced]


class FakeIsolatedDataSourceFactory:
    """默认隔离策略 Fake 工厂：每次 ``create()`` 返回独立 Fake 实例。"""

    share_policy = "isolated"

    def __init__(self, raw_chats=None, messages=None):
        self._raw_chats = copy.deepcopy(list(raw_chats or []))
        self._messages = copy.deepcopy(dict(messages or {}))

    def create(self) -> FakeChatDataSource:
        return FakeChatDataSource(self._raw_chats, self._messages)


class FakeSharedDataSourceFactory:
    """Fake 共享例外工厂：多次 ``create()`` 返回同一个不可变实例。

    共享前提（基线 4.3）：纯内存、无共享可变状态、无外部资源、线程安全、
    无线程亲和性；仅限 Fake 测试/演示，不得据此推导真实数据源可以共享。
    共享实例没有需要独占释放的外部资源，不提供 ``close()``。
    """

    share_policy = "shared"

    def __init__(self, raw_chats=None, messages=None):
        self._instance = FakeChatDataSource(raw_chats, messages)

    def create(self) -> FakeChatDataSource:
        return self._instance
