# 桌面应用第二阶段接口审查

> 日期：2026-11-09
> 只读分析，未修改任何代码

## 一、现有代码结构

### 命令行入口
`export.py` 末尾 `if __name__ == "__main__":` 块中使用 argparse 解析参数，然后执行导出。

### 可复用核心函数（不依赖 argparse）

| 函数 | 位置 | 输入 | 输出 |
|------|------|------|------|
| `build_nickname_map(db)` | export.py:59 | WeChatDB 实例 | dict（wxid->显示名） |
| `load_chat_messages(db, user, limit, start, end)` | export.py:95 | db, username, limit/start/end | list[dict] 消息 |
| `build_media_map(db, user, msgs, account_dir, out_media_dir)` | export.py:117 | db, username, msgs, 路径 | dict（媒体映射） |
| `render_txt(chat, msgs, nick_map, out_path)` | export.py:162 | 会话/消息/昵称映射/路径 | 路径 |
| `render_csv(...)` | export.py:176 | 同上 | 路径 |
| `render_json(...)` | 类似 | 同上 | 路径 |
| `render_html(...)` | 类似 | 同上 + media_map | 路径 |
| `export_xlsx(...)` | exporters/xlsx_exporter.py | 会话/消息/昵称映射/路径 | 路径 |

### WeChatDB 接口
- `WeChatDB(db_dir, account)`：初始化（含密钥获取和解密，1-2 分钟）
- `db.list_message_chats()`：返回会话列表，每项含 name/username/message_count
- `db.get_messages(user, limit, offset)`：分页读取消息
- `db.get_message_row(user, local_id, local_type, shard)`：取原始行

### 结论：核心函数可直接复用
所有渲染函数和 load_chat_messages 都是纯函数，接收参数返回结果，不依赖 argparse 全局状态。GUI 可以直接调用。

## 二、需要适配的部分

### main() 中的导出循环
当前在 `__main__` 块中，硬编码了：
- print 输出进度
- 会话筛选逻辑
- 输出目录创建
- 文件名冲突处理

GUI 需要把这个循环搬到 worker 中，但逻辑可直接复制。

### WeChatDB 初始化
WeChatDB() 构造函数会读取密钥解密数据库，耗时长。必须在 QThread 中执行，不能在主线程。

## 三、后台任务方案

```
QThread(ExportWorker)
  ├── 信号 progress(int, int, str)  # 当前/总数/会话名
  ├── 信号 log(str)                  # 日志
  ├── 信号 finished_ok(dict)         # 结果统计
  ├── 信号 failed(str)               # 错误信息
  └── 协作式取消：检查 self._cancel 标志
```

导出循环中每个会话完成后检查 `self._cancel`，设置后立即退出循环。

## 四、导出页面设计

| 控件 | 数据来源 | 后端是否提供 |
|------|---------|------------|
| 会话列表 | db.list_message_chats() | ✅ |
| 会话搜索框 | 前端过滤 | - |
| 多选会话 | QListWidget checkboxes | - |
| 格式选择 | 5 个复选框 | ✅ 后端支持 |
| 时间范围 | QDateEdit | ✅ load_chat_messages 支持 |
| 输出目录 | QSettings 读取 + 浏览 | ✅ 设置页已有 |
| 开始/取消按钮 | - | - |
| 进度条 | worker progress 信号 | - |
| 结果统计 | worker finished_ok 信号 | - |

## 五、依赖管理

建议新增 `requirements-gui.txt`：
```
PySide6==6.12.0
```
不放入 requirements.txt，因为命令行用户不需要 GUI。

## 六、第二阶段开发顺序

1. 创建 gui/workers/export_worker.py（QThread 封装导出循环）
2. 替换 export_page.py 占位页为真实界面
3. 接入会话列表加载
4. 接入导出执行和进度
5. 测试

## 七、风险

- WeChatDB 初始化在后台线程，首次 1-2 分钟需显示等待提示
- 取消标志只在会话间检查，单会话导出中无法中断
- 媒体归档复制文件可能很慢，需要进度反馈

## 八、结论

**现有导出模块具备接入 GUI 的条件。** 核心函数全部可复用，只需把 main() 中的导出循环搬到 QThread worker 中，不修改业务代码。
