# search.py 异常隔离修复报告

> 时间：2026-11-08

## 修复前问题

content 为 dict/list/bytes/int 等非字符串类型时，`content.lower()` 抛 AttributeError，中断整个会话搜索和跨会话搜索。

## 修改内容

### search.py
```python
# 修改前
content = m.get("content") or ""
if kw in content.lower():

# 修改后
content = m.get("content")
if not isinstance(content, str):
    continue
if kw in content.lower():
```

非字符串 content 的消息被**跳过**，不参与关键词搜索。

### _test_search.py 新增测试
- 13 非字符串不崩溃：None/空串/dict/list/bytes/int 均不崩溃，前后正常消息仍匹配
- 14 跨会话异常不扩散：一个会话有异常消息，其他会话正常搜索

## 回归测试结果

| 测试文件 | 结果 |
|---------|------|
| _test_search.py | 17 passed, 0 failed |
| _test_xlsx.py | 全部通过 |
| _test_file_archive.py | 15 passed, 0 failed |
| _test_media.py | 全部通过 |

## 修改文件

- search.py（1 处修改）
- _test_search.py（新增 2 项测试）

## 未解决

- HTML 导出基本结构测试仍缺
- 真实数据库验收未执行
