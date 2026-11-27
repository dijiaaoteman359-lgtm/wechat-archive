# Moect 导出能力分析

> 重点：账号识别、会话识别、读取、分页/批量、时间筛选、排序、去重、媒体关联、HTML/TXT/CSV/JSON/Excel 生成。

## 1. 导出格式矩阵（v1.2.7）

| 格式 | 模块 | 实现方式 |
|---|---|---|
| HTML | wx4/export.py:export_html | 内联 CSS+JS 单文件，气泡布局，搜索/时间切换 |
| TXT | wx4/export.py:export_txt | `[时间] 发送者\n正文` |
| CSV | wx4/export.py:export_csv | utf-8-sig，9 列 |
| JSON | wx4/export.py:export_json | 完整消息 dict 数组 |
| JSONL | （core/exporting.py 编排，推断） | 每行一条 JSON |
| Markdown | （core/exporting.py 编排，推断） | 消息表格/列表 |
| **Excel (.xlsx)** | core/excel_export.py | xlsxwriter 流式多 sheet |
| ZIP/AES-256 | core/archive_packaging.py | 导出后可选加密归档 |

> README 早期版本列了 6 种（HTML/JSON/JSONL/TXT/CSV/MD），v1.2.7 起加 Excel 共 7 种。

## 2. 账号识别

**自动探测优先级**（wx4/paths.py）：
1. `%APPDATA%\Tencent\xwechat\config\*.ini` → `MyDocument:` 或绝对路径
2. 注册表 `HKCU\Software\Tencent\Weixin\FileSavePath`
3. Shell Folders Personal（处理 OneDrive 重定向）
4. 所有盘符浅层扫 `xwechat_files`
5. 用户手动选目录（容错识别 xwechat_files/db_storage/账号目录/session）

**账号选择**：
- `list_account_dirs()` 列所有 `<wxid>_<4hex>`，按 db_storage 下文件 mtime 倒序
- 不指定 wxid 时默认选最近用过的
- 支持 `--account wxid_xxx` 或目录名前缀模糊匹配
- `all_users\login\<wxid>\key_info.db` 辅助列登录过的账号

## 3. 好友 / 群聊识别

**会话分类 `session_category(username)`**：
- 以 `@chatroom` 结尾 → `group`
- 以 `gh_` 开头，或 contact.verify_flag & 8 → `official`（公众号/服务号）
- `local-msg:` / `filehelper` / `fmessage` / `medianote` / `newsapp` / `weixin` / `qqmail` / `tmessage` → `other`
- 其余 → `friend`

**群成员**：
- contact.db/chat_room: id → username
- contact.db/chatroom_member: room_id, member_id → 反查 contact.#id
- 群无昵称时：前 3 个成员名 + "(N人)"
- 群消息 real_sender_id 通过 Name2Id 翻译成 wxid

## 4. 聊天记录读取

**入口**：`Wx4Data.messages(username, limit, start, end, ascending)`

- 表名：`Msg_<md5(username_utf8)>`
- 跨 message_0..N.db 所有分片找表
- 片内 `order by sort_seq asc, local_id asc`
- Python 侧归并排序键：`(create_time, shard, local_id)`
- 只读连接 `?mode=ro`，不锁微信

**孤儿会话补全**：
- 不只信 SessionTable
- 扫所有分片的所有 `Msg_<md5>` 表，发现 SessionTable 里没有的会话
- 取该表最新一条做摘要，归类 `local-msg:<table>`

## 5. 分页与批量处理

- **Moect 是"一次性把整个会话读到内存再导出"**：`data.messages(username)` 不带 limit
  返回该会话全部消息
- limit 参数语义：ascending=True 时取末尾 N 条（最近 N 条），False 时取开头 N 条
- 跨片合并在 Python 侧做（不是 SQL UNION），因为表名跨库
- 导出任务在后台线程，逐会话串行；progress 回调推前端
- Excel 写盘时用 `constant_memory=True`，不把所有行驻留内存；每 200 行 progress
- **没有 SQL 级 OFFSET/LIMIT 分页**——30 万条消息的大会话（如我们 7 万条的"杨祎航"）会一次性 list 进内存
  → 这是 Moect 的一个性能弱点，我们可改进

## 6. 时间筛选

- 参数 `start` / `end`：unix 秒
- 在 Python 侧过滤（读完整个会话后再筛）
- UI 层用 react-day-picker 选北京时间范围
- 导出文件名不编码时间范围，靠任务记录区分

## 7. 消息排序

- 片内：`sort_seq asc, local_id asc`
- 跨片：`(create_time, shard, local_id)` 升序
- 系统消息（kind=system）在 HTML 里居中灰字，不参与气泡对齐
- `is_sender`：`sender_wxid == self.wxid`

## 8. 重复记录处理

- **Moect 没做显式去重**。它依赖：
  - WAL 合并只应用最新 committed 帧（天然避免旧页重复）
  - quick_check 失败时重试快照
  - 文件名按会话名+username，重名覆盖（不像我们加了 `_1` 后缀）
- 时间戳副本 `xxx (1).db` 在 `_scan_dbs` 里被正则忽略

## 9. 图片 / 视频 / 语音 / 文件关联

| 媒体 | 定位方式 | 解密/转码 | 导出后路径 |
|---|---|---|---|
| 图片 | 消息 content/packed_hex 里的 32 位 md5 → `msg/attach/<md5(username)>/<md5>.dat` | V1 固定 key / V2 账号 key / 老版 XOR | `media/<会话>/image/img_<时间>_<md5前8>.jpg` |
| 缩略图 | `<md5>_h.dat` | 同上 | 同目录 |
| 视频 | `msg/video/` 明文目录 | 无需解密 | `media/video/...` |
| 文件 | `msg/file/` 明文目录 | 无需解密 | `media/file/...` |
| 语音 | `VoiceInfo.voice_data` by (chat_name_id, svr_id) | pysilk-mod 转 WAV | `media/<会话>/voice/voice_<时间>_<svrid>.wav` |
| 头像 | contact.big_head_url/small_head_url（URL 缓存） | 缓存 | HTML 里 `<img src>` |
| 表情包 | wxgf 格式，sticker_cache.py | 独立解码 | 资源目录 |

**导出选项**：可单独跳过图片/动画表情/视频/语音/文件内容；快速导出跳过所有资源和头像；系统消息和头像可独立开关。

## 10. HTML 生成

- 单文件内联 CSS（`HTML_CSS`）+ 单文件内联 JS（`HTML_JS`）
- 气泡布局：`.msg.me` 右对齐绿气泡（#95ec69），他人左对齐白气泡
- 系统消息居中灰字
- 顶部 sticky header：标题、元信息、搜索框、时间切换按钮
- 搜索：`input.oninput` 实时过滤 `e.dataset.t`（预存 text.lower()）
- 图片：`<img loading="lazy">`，未解密 .dat 显示"[图片未解密]"链接
- 语音：`<a>` 下载 .silk（WAV 转码在 core/media_codec 完成）
- 批量导出时多会话可在顶部切换（README 描述）
- 主题色 8 套随导出（themes.py）

## 11. TXT 生成

```
会话：<显示名> (<username>)
导出时间：<ts>  共 N 条消息
======================================================================

[2024-01-01 12:00:00] 我
正文内容

[2024-01-01 12:01:00] 张三
正文内容
  [附件] img_xxx.jpg ; voice_yyy.silk
```

- utf-8 无 BOM
- 附件独占一行，以 `  [附件] ` 开头

## 12. Excel (.xlsx) 导出

**实现要点**（core/excel_export.py）：
- 库：xlsxwriter（不是 openpyxl）
- 模式：`constant_memory=True`（流式），`use_zip64()`
- 列（10 列）：
  | 列 | 内容 |
  |---|---|
  | A | 时间 |
  | B | 会话 |
  | C | 发送者 |
  | D | 发送者 UID |
  | E | 消息类型 |
  | F | 内容 |
  | G | 消息 ID（server_id 字符串） |
  | H | 附件路径 |
  | I | 资源说明 |
  | J | 内容分段号（`2/5`） |
- 表头加粗、淡紫底色 #ECE6FA
- 内容列 `num_format='@'`（文本格式，防止长数字/科学计数）
- 全部 `write_string`，关闭 `strings_to_formulas` / `strings_to_urls`（**防 CSV/Excel 公式注入**）
- 单 sheet 满 1,048,576 行自动新建 `聊天记录_N`
- 单元格内容超 32700 字符切多段，第 J 列标 `n/N`
- 冻结首行、自动筛选、列宽预设
- 每 200 行 progress，每行 cancel()

## 13. 与我们现有工具（重制版/export.py）的差距

| 能力 | 我们现状 | Moect | 差距 |
|---|---|---|---|
| HTML | 已做（气泡） | 已做（+搜索/主题/懒加载） | 缺搜索框、主题 |
| TXT | 已做 | 已做 | 基本持平 |
| CSV | 已做 | 已做（utf-8-sig） | 我们需加 BOM |
| JSON | 已做 | 已做（bytes→hex） | 持平 |
| **Excel** | **无** | **有（流式多 sheet）** | **需补** |
| Markdown/JSONL | 无 | 有 | 可选 |
| 图片解密 | 无（只导出文本） | 三代 .dat 全解 | 大差距 |
| 语音转 WAV | 无 | pysilk-mod | 大差距 |
| 视频/文件拷贝 | 无 | 明文目录拷贝 | 中差距 |
| 合并转发 | 无 | bounded 递归 | 中差距 |
| 引用回复 | 无 | 有（_quote） | 中差距 |
| 群成员解析 | 有（Name2Id） | 有（+chatroom_member） | 持平 |
| 孤儿会话扫描 | 无 | 有 | 小差距 |
| 时间筛选 | 有（命令行） | 有（UI 日期选择器） | 持平 |
| ZIP/AES 归档 | 无 | 有 | 可选 |
| 演示数据 | 无 | 有 | 开发友好 |
