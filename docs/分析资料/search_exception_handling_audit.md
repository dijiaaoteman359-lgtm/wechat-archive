# search.py 单条消息异常隔离审查

> 时间：2026-11-08

## 一、问题定位

### 异常发生位置
`search_in_chat()` 第 64 行：`if kw in content.lower()`

### 触发条件
第 63 行 `content = m.get("content") or ""`：
- content 为 None → 返回空字符串，安全
- content 为字符串 → 正常
- content 为 **dict / list / bytes / int 等非字符串类型** → `content.lower()` 抛 AttributeError

### 影响范围
- 异常在 for 循环内抛出，无 try/except 包裹
- **中断当前会话搜索**，后续消息不再处理
- search_all_chats() 调用 search_in_chat() 时，异常会向上传播，**中断整个跨会话搜索**

### 非字符串 content 的可能类型
根据 WeChatDB 返回的消息字典：
- 文本消息：字符串（正常）
- 图片/视频/系统消息：content 可能为空或非字符串
- 异常消息：content 可能为 bytes、dict、None

## 二、最小修复方案

在 for 循环内，对关键词匹配部分加 try/except：

```python
# 关键词匹配
content = m.get("content")
if not isinstance(content, str):
    continue  # 非文本消息不参与关键词搜索
if kw in content.lower():
    ...
```

**理由：**
- 搜索只对文本消息有意义，非字符串 content 本身就不应该被关键词匹配
- `isinstance(content, str)` 比 try/except 更明确，不吞其他异常
- 不强制 str() 转换（dict/bytes 转字符串会产生无意义的搜索结果）

## 三、测试设计

| 测试数据 | 预期行为 |
|---------|---------|
| 正常字符串 "吃饭了吗" | 正常匹配 |
| content 为 None | 跳过，不崩溃 |
| content 为 dict | 跳过，不崩溃 |
| content 为 bytes | 跳过，不崩溃 |
| 异常消息前后均有正常消息 | 正常消息仍能被搜索到 |

## 四、结论

- **已确认：** content 为 dict 时崩溃（实测 AttributeError）
- **影响：** 单条异常消息中断整个会话搜索，进而中断跨会话搜索
- **修复方案：** 在关键词匹配前加 isinstance 类型检查，非字符串跳过
- **不修改代码，等待确认**
