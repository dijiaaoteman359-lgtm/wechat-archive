# -*- coding: utf-8 -*-
"""真实数据源适配器单元测试（不连接真实微信库）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gui.data_source.real import WeChatChatDataSource, WeChatDataSourceFactory
from gui.data_source.protocol import ChatListDiagnostics


class FakeDB:
    def __init__(self, db_dir=None, account=None):
        self.db_dir = db_dir
        self.account = account
        self.wxid = "wxid_self"
        self.account_dir = os.environ.get("TEMP", ".")
        self.closed = False
        self.calls = []
        self.chats = [
            {"username": "wxid_a", "name": "甲", "message_count": 2},
            {"username": "wxid_b", "name": "乙", "message_count": 0},
        ]

    def list_message_chats(self):
        self.calls.append(("list",))
        return [dict(c) for c in self.chats]

    def get_messages(self, user, limit=20, offset=0):
        self.calls.append(("get", user, limit, offset))
        if user == "wxid_a" and offset == 0:
            return [{"local_id": 1, "content": "你好"}]
        return []

    def get_self_info(self):
        return {"nick_name": "我"}

    def close(self):
        self.closed = True


def main():
    passed = 0
    failed = 0

    def check(name, cond):
        nonlocal passed, failed
        if cond:
            print("  OK  " + name)
            passed += 1
        else:
            print("  FAIL " + name)
            failed += 1

    created = []

    def db_factory(db_dir=None, account=None):
        db = FakeDB(db_dir=db_dir, account=account)
        created.append(db)
        return db

    factory = WeChatDataSourceFactory(db_factory=db_factory)
    check("真实工厂标识", factory.real_source is True)
    check("独立实例策略", factory.share_policy == "isolated")
    ds1 = factory.create()
    ds2 = factory.create()
    check("每次 create 独立底层连接", ds1.database is not ds2.database)
    check("底层连接参数保留", created[0].db_dir is None and created[0].account is None)
    check("会话列表代理", ds1.list_message_chats()[0]["username"] == "wxid_a")

    chats, diag = ds1.list_message_chats_with_diagnostics()
    check("诊断返回结构", isinstance(diag, ChatListDiagnostics))
    check("消息查询参数透传", ds1.get_messages("wxid_a", limit=1, offset=0)[0]["local_id"] == 1)
    check("只读属性代理", ds1.account_dir == created[0].account_dir)

    ds1.close()
    check("关闭幂等第一次", ds1.closed is True and created[0].closed is True)
    ds1.close()
    check("关闭幂等第二次", created[0].closed is True)
    closed_guard = False
    try:
        ds1.list_message_chats()
    except RuntimeError:
        closed_guard = True
    check("关闭后拒绝读取", closed_guard)

    check("第二次数据源未受影响", ds2.closed is False and created[1].closed is False)
    ds2.close()

    # 动态 provider
    state = {"dir": "", "account": ""}
    f2 = WeChatDataSourceFactory(
        db_dir_provider=lambda: state["dir"],
        account_provider=lambda: state["account"],
        db_factory=db_factory,
    )
    tmp_dir = os.environ.get("TEMP", ".")
    state["dir"] = tmp_dir
    state["account"] = "acct_1"
    ds3 = f2.create()
    check("动态 provider 生效", created[-1].db_dir == tmp_dir and created[-1].account == "acct_1")
    ds3.close()

    # 目录不存在时提前失败
    state["dir"] = os.path.join(tmp_dir, "no_such_wechat_dir_xyz")
    before = len(created)
    try:
        f2.create()
        raised = False
    except RuntimeError as e:
        raised = "不存在" in str(e) or "不可访问" in str(e)
    check("无效数据目录提前失败", raised and len(created) == before)

    # 空 database 拒绝
    try:
        WeChatChatDataSource(None)
        rejected = False
    except RuntimeError:
        rejected = True
    check("空 database 拒绝", rejected)

    print("\n结果: %d passed, %d failed" % (passed, failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
