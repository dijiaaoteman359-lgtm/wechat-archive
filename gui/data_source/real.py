# -*- coding: utf-8 -*-
"""真实 WeChatDB 数据源适配器（E5-1B）。

设计边界：
- 工厂只在后台任务线程内调用 ``create()``；
- 每次 create 返回独立的 ``WeChatChatDataSource``，内部持有独立 ``WeChatDB``；
- 数据源关闭只关闭本实例，不触碰其他任务实例；
- 真实数据库只读，不在此模块中创建、修改或移动微信原始文件。

本模块不改变 ``wechatauto/db.py`` 的既有行为，只在 GUI 与新数据源协议之间
提供薄适配层。真实导出 Worker 通过 ``database`` 属性复用既有导出核心。
"""
from __future__ import annotations

import os

from .protocol import ChatListDiagnostics


class WeChatChatDataSource:
    """把 ``WeChatDB`` 包装成 GUI 数据源协议。

    ``list_message_chats`` / ``get_messages`` 直接复用真实数据库实现；
    ``database`` 属性仅供同线程内的导出 Worker 复用核心导出函数。
    """

    def __init__(self, database):
        if database is None:
            raise RuntimeError("真实数据源初始化失败：database 为空")
        self._db = database
        self._closed = False

    @property
    def database(self):
        """返回底层 WeChatDB；只允许创建它的后台线程使用。"""
        self._ensure_open()
        return self._db

    @property
    def closed(self) -> bool:
        return self._closed

    def _ensure_open(self):
        if self._closed:
            raise RuntimeError("真实数据源已关闭，禁止继续读取")

    def list_message_chats(self) -> list[dict]:
        self._ensure_open()
        return self._db.list_message_chats()

    def list_message_chats_with_diagnostics(self):
        """真实适配器不做额外规范化，Loader 会执行统一防御性校验。"""
        return self.list_message_chats(), ChatListDiagnostics()

    def get_messages(self, user: str, limit: int = 20, offset: int = 0) -> list[dict]:
        self._ensure_open()
        return self._db.get_messages(user, limit=limit, offset=offset)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._db.close()
        finally:
            self._db = None

    def __getattr__(self, name):
        """兼容导出核心对 WeChatDB 的只读属性和方法访问。"""
        # 防止初始化过程中访问私有字段时递归
        if name in ("_db", "_closed"):
            raise AttributeError(name)
        db = object.__getattribute__(self, "_db")
        if db is None:
            raise RuntimeError("真实数据源已关闭")
        return getattr(db, name)


class WeChatDataSourceFactory:
    """每次 create 返回独立真实数据源。

    ``db_dir_provider`` / ``account_provider`` 可为可调用对象，使设置页保存后
    后续任务自动使用新值，而无需重建页面。测试可注入 ``db_factory``。
    """

    share_policy = "isolated"
    real_source = True

    def __init__(self, db_dir=None, account=None, db_dir_provider=None,
                 account_provider=None, db_factory=None):
        self._db_dir = db_dir
        self._account = account
        self._db_dir_provider = db_dir_provider
        self._account_provider = account_provider
        self._db_factory = db_factory

    def _resolve(self):
        if callable(self._db_dir_provider):
            db_dir = self._db_dir_provider()
        else:
            db_dir = self._db_dir
        if callable(self._account_provider):
            account = self._account_provider()
        else:
            account = self._account
        db_dir = (db_dir or "").strip() if isinstance(db_dir, str) else db_dir
        account = (account or "").strip() if isinstance(account, str) else account
        if db_dir and not os.path.isdir(db_dir):
            raise RuntimeError("微信数据目录不存在或不可访问: %s" % db_dir)
        return db_dir, account or None

    def create(self):
        db_dir, account = self._resolve()
        if self._db_factory is not None:
            db = self._db_factory(db_dir=db_dir, account=account)
        else:
            from wechatauto.db import WeChatDB
            db = WeChatDB(db_dir=db_dir, account=account)
        return WeChatChatDataSource(db)
