# 第三方依赖接口分析

> 时间：2026-11-08

## 一、调用清单

自研代码只导入 `wechatauto.db.WeChatDB` 一个类。实际调用的接口：

| 接口 | 调用位置 | 用途 | 返回字段使用 |
|------|---------|------|-------------|
| `WeChatDB(dbdir, account)` | export.py 初始化 | 连接数据库 | — |
| `db.wxid` | export.py | 当前账号 | 只读属性 |
| `db.account_dir` | export.py | 账号目录路径 | 媒体文件定位 |
| `db.get_self_info()` | export.py | 当前用户昵称 | nick_name |
| `db.list_message_chats()` | export.py、search.py | 会话列表 | username, name, message_count |
| `db.get_messages(user, limit, offset)` | export.py、search.py | 分页消息 | local_id, type, content, create_time, sender_username, shard |
| `db.get_message_row(user, local_id, local_type, shard)` | export.py | 单条消息完整数据 | packed_info（视频归档用） |

私有属性（直接访问）：
- `db._db_files`、`db._keys`、`db._open(rel)` — 仅 export.py 第 63-69 行做调试输出

## 二、耦合关系

```
export.py ──┬── WeChatDB（初始化 + 会话列表 + 分页消息 + 单条消息）
            └── _db_files/_keys/_open（仅调试输出）

search.py ──┬── list_message_chats()
            └── get_messages()（分页遍历）

exporters/ ── 不直接调用 wechatauto，只消费传入的 msg dict
```

**耦合点：** 所有数据读取都通过 WeChatDB。exporters/ 完全解耦，只处理消息字典。

## 三、可以独立保留的功能

- HTML/TXT/CSV/JSON/XLSX 导出逻辑
- 媒体归档逻辑（exporters/media_archiver.py）
- 搜索逻辑（search.py 的匹配、HTML 渲染、分页遍历算法）

这些功能只依赖消息字典的数据结构，不关心数据来源。

## 四、合法替代方案

**无。**

微信 4.x 本地数据库是 SQLCipher 加密的，腾讯没有提供官方 API 或导出接口。合法的用户数据导出途径只有微信客户端自带的"迁移聊天记录"功能（迁移到另一台设备），不是程序化接口。

不存在官方支持、公开文档明确的数据读取方式。

## 五、替换工作量

如果要替换 wechatauto，需要重新实现：
1. SQLCipher 密钥获取（当前依赖进程内存读取）
2. 数据库解密和分片合并
3. 消息查询接口

这是本项目的核心技术难点，替换工作量等同于重写 wechatauto/db.py，且仍需解决密钥来源问题。

## 六、建议

**保留现有架构。**

理由：
- exporters/ 和 search.py 已经与数据层解耦
- 真正耦合的只有 export.py 里的初始化和消息查询
- 没有合法替代方案
- wechatauto 是 Apache-2.0，许可证清晰

**可选改进：** 后续可在 export.py 和 search.py 之间加一个薄适配层（把 WeChatDB 接口抽象成 Protocol），方便未来替换。但当前规模不需要。
