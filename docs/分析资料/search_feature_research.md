# v1.1 聊天记录检索系统技术调查

> 调查时间：2026-11-08
> 范围：只调查，不修改代码

## 一、现有接口能力清单

| 接口 | 能力 | 关键词搜索 | 时间筛选 | 分页 |
|------|------|-----------|---------|------|
| `get_messages(user, limit, offset)` | 按会话分页取消息（DESC） | ❌ | ❌（客户端过滤） | ✅ |
| `get_message_row(user, local_id, shard)` | 取单条原始字段 | ❌ | ❌ | ❌ |
| `list_message_chats()` | 列出所有会话 | ❌ | ❌ | ❌ |
| `search_contact(keyword)` | 搜联系人昵称/备注 | ✅（联系人） | ❌ | ✅ |

**关键限制：** 数据库 content 字段是 zstd 压缩的 bytes，SQL 层无法直接 LIKE 搜索。友好 content 是 Python 层解压后的字符串。

## 二、数据查询流程

1. `get_messages` 跨分片合并，按 sort_seq DESC 排序，分页返回
2. 每条消息返回：local_id、shard、type、content（已解压字符串）、create_time、sender_username
3. 时间过滤在 `load_chat_messages` 里用 Python 列表推导做（先全量加载再过滤）

## 三、方案比较

### 方案 A：Python 内存搜索（基于现有接口）

**做法：** 用 `get_messages` 分页遍历指定会话，在 Python 里对 content 字符串做 `keyword in content` 匹配。

| 维度 | 评价 |
|------|------|
| 开发成本 | 极低（~100 行） |
| 搜索速度 | 单会话 75k 条约 2-3 秒（遍历+子串匹配） |
| 跨会话搜索 | 需要遍历所有 199 个会话，约 30-60 秒 |
| 维护难度 | 无新依赖，无需建索引 |
| 数据一致性 | 永远最新（实时读 db） |
| 兼容性 | 不需要 FTS5，纯 Python |

### 方案 B：SQLite FTS5 独立索引

**做法：** 首次运行时把全部消息解压后灌入本地 FTS5 数据库，之后搜索走 FTS5。

| 维度 | 评价 |
|------|------|
| 开发成本 | 高（索引构建、增量更新、数据库迁移） |
| 搜索速度 | 毫秒级 |
| 跨会话搜索 | 快 |
| 维护难度 | 需要处理微信新增消息的增量同步、索引重建 |
| 数据一致性 | 可能滞后（需要手动重建索引） |
| 兼容性 | 依赖 SQLite 编译时启用 FTS5（Python 自带的通常启用） |

## 四、推荐方案

**推荐方案 A（Python 内存搜索）。**

原因：
1. 用户场景是"偶尔搜一下自己的聊天记录"，不是高频搜索服务
2. 30 万条消息全量遍历也就几秒，完全可接受
3. 不需要额外维护索引，永远和微信数据库一致
4. 零新依赖，不引入 SQLite FTS5 的兼容性问题
5. 如果未来真的慢了，再加 FTS5 也不迟

## 五、v1.1 模块设计建议

新增 `search.py`：

```
search.py
├── search_in_chat(db, user, keyword, start=None, end=None, msg_type=None)
│   单会话搜索：分页遍历 get_messages，Python 子串匹配
├── search_all_chats(db, keyword, ...)
│   跨会话搜索：遍历 list_message_chats，逐个会话搜
├── get_context(db, user, local_id, shard, before=5, after=5)
│   上下文：用 get_message_row 定位，再前后偏移取消息
└── render_search_html(results, out_path)
    搜索结果页
```

## 六、预计修改文件

- 新增 `search.py`：搜索逻辑
- 新增 `_test_search.py`：虚构测试
- `export.py`：加 `--search` 命令行参数入口（可选）

## 七、测试计划

- 正常关键词搜索
- 无结果
- 大小写敏感/不敏感
- 时间范围过滤
- 消息类型过滤
- 上下文前后 5 条
- 空关键词
- 特殊字符（正则元字符）
- 跨会话搜索

## 八、尚未确认

1. 跨会话搜索 30 万条消息的实际耗时（预计 30-60 秒）
2. 是否需要 GUI（当前规划是命令行 + HTML 结果页）
3. 搜索结果是否需要导出
