# -*- coding: utf-8 -*-
"""数据源适配层（E1 骨架）。"""
from .protocol import (
    ChatDataSource,
    ChatListDiagnostics,
    ClosableDataSource,
    DataSourceFactory,
    DiagnosticChatDataSource,
)
from .fake import (
    FakeChatDataSource,
    FakeIsolatedDataSourceFactory,
    FakeSharedDataSourceFactory,
)
from .real import WeChatChatDataSource, WeChatDataSourceFactory

__all__ = [
    "ChatDataSource",
    "ChatListDiagnostics",
    "ClosableDataSource",
    "DataSourceFactory",
    "DiagnosticChatDataSource",
    "FakeChatDataSource",
    "FakeIsolatedDataSourceFactory",
    "FakeSharedDataSourceFactory",
    "WeChatChatDataSource",
    "WeChatDataSourceFactory",
]
