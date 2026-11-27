# Moect 模块分析

> 逐文件拆解职责、关键函数、输入输出、与其他模块的依赖。
> 路径相对仓库根。

## 1. 模块总览

```
Moect/
├─ app.py / edge_app.py / publisher_app.py   三个入口（普通版/Edge/发布器）
├─ build.py / build_publisher.py              PyInstaller 打包脚本
├─ updater.py / windows.manifest              自更新
├─ requirements.txt
├─ wx4/                     微信 4.x 专项（≈整个读取/解密核心）
│   ├─ paths.py             数据目录探测
│   ├─ key.py               内存取密钥
│   ├─ decrypt.py           库页级解密 + WAL
│   ├─ common.py             加密常量/HMAC校验
│   ├─ reader.py             Wx4Data：会话/消息/联系人模型
│   ├─ media.py              .dat 图片解密、语音 SILK、视频文件拷贝
│   ├─ export.py             TXT/CSV/JSON/HTML 直出
│   ├─ forward.py            合并转发解析
│   ├─ cli.py / gui.py      CLI 与 PySide 备选壳
│   └─ common.py
├─ core/                    应用壳与产品功能
│   ├─ service.py           pywebview JS API（前端 ↔ Python）
│   ├─ data.py              数据模型/状态
│   ├─ exporting.py         导出任务编排（进度/取消/后台线程）
│   ├─ export_options.py     导出参数
│   ├─ excel_export.py      XLSX 流式写出
│   ├─ archive_packaging.py  ZIP + AES-256 压缩归档
│   ├─ account_exporting.py / account_assets.py
│   ├─ media_codec.py       SILK→WAV、ffmpeg
│   ├─ media_preview.py / image_recovery.py / stickers.py
│   ├─ avatars.py / sticker_cache.py
│   ├─ sns_codec.py          朋友圈
│   ├─ online.py / online_protocol.py / publisher_*.py   公告/更新
│   ├─ storage.py / paths.py / resources.py
│   ├─ themes.py / window_*.py / window_state.py
│   ├─ demo.py              虚构演示数据
│   ├─ selfcheck.py / diagnostics.py / version.py
├─ frontend/                React 19 + Vite + Tailwind 4
├─ installer/               Inno Setup 脚本
├─ scripts/ / tests/ / docs/
└─ ui/ ui-qce/              图标与资源
```

## 2. wx4/paths.py —— 微信数据目录/账号探测

**职责**：在没有用户输入的情况下，自动找到 `xwechat_files` 根目录与所有账号。

**关键函数**：
- `get_install_path()`：注册表 `HKCU\Software\Tencent\Weixin\InstallPath`
- `get_weixin_exe()`：在安装目录下找版本号子目录里的 `Weixin.exe`（按版本号排序）
- `_roots_from_config()`：读 `%APPDATA%\Tencent\xwechat\config\*.ini`，
  内容是 `MyDocument:` 时回退到 Shell Folders 的 Personal；否则当绝对路径用
- `_roots_from_registry()`：`HKCU\Software\Tencent\Weixin\FileSavePath` 兜底
- `_documents_dir()`：处理 OneDrive 重定向（先 User Shell Folders，再 Shell Folders）
- `_quick_scan_drives()`：前两种都失败时，遍历所有盘符浅层扫 `Users/Documents/.../xwechat_files`
- `list_account_dirs()`：列 `<root>\<wxid>_<4hex>\`，按 db_storage 下文件 mtime 倒序（最近用过的在前）
- `split_wxid()`：正则 `^(?P<wxid>.+?)_(?P<suffix>[0-9a-fA-F]{4})$`
- `list_logged_in_wxids()`：看 `all_users\login\<wxid>\key_info.db` 是否存在
- `find_account(wxid=None)`：不指定时返回最近使用账号；支持前缀模糊匹配
- `selected_account_dirs(user_picked)`：用户手动选目录时的容错（选到 session/db_storage/账号目录都能识别）

**错误信息很产品化**：选到安装目录、选到 3.x 的 `Msg/MicroMsg.db` 都给出人话提示。

## 3. wx4/common.py —— SQLCipher 4 参数

```
PAGE_SZ   = 4096
KEY_SZ    = 32
SALT_SZ   = 16   # 第1页前16字节
IV_SZ     = 16
HMAC_SZ   = 64
RESERVE_SZ= 80   # 每页尾部 = IV(16) + HMAC(64)
KDF_ITER  = 256000
```

- `derive_enc_key(passphrase, salt)` = PBKDF2-HMAC-SHA512(pass, salt, 256000, dklen=32)
- `hmac_for_page1`：mac_salt = salt XOR 0x3A；mac_key = PBKDF2(enc_key, mac_salt, 2)；
  HMAC-SHA512 覆盖 page1[SALT : PAGE_SZ-RESERVE+IV] + `<pgno=1, little-endian uint32>`
- `verify_enc_key(enc_key, page1)`：比对 page1 末尾 64 字节
- `is_sqlcipher4(page1)`：前 16 字节不是 `SQLite format 3\0` 即视为加密

> 与我们已验证的链路完全一致：PBKDF2-HMAC-SHA512 / 256000 / reserve=80。

## 4. wx4/key.py —— 从 Weixin.exe 内存提取主密钥

**对象**：32 字节 DB passphrase/enc_key。

**核心常量**：
- `CONFIG_CIPHER_NAME = b"com.Tencent.WCDB.Config.Cipher"`
- `CONFIG_XOR_MASK = bytes.fromhex("d2c7442458020000004889442450488b450048844c2448488944254048584c24")`
- `CONFIG_LITERAL_RE = rb"[xX]'([0-9a-fA-F]{64,192})'"`
- `MAX_USER_ADDRESS = 0x0000800000000000`（用户态地址空间上限，过滤内核/系统区）

**扫描流程（KeyExtractor.scan_process）**：
1. `find_weixin_processes()`：psutil 枚举所有 Weixin.exe，按 RSS 降序（主进程最大）
2. `enable_debug_privilege()`：尝试开 SeDebugPrivilege
3. `OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ)`
4. `VirtualQueryEx` 枚举已提交、可读的内存区域（Protect ∈ {0x02,0x04,0x08,0x10,0x20,0x40,0x80}）
5. 每 2MB 一块读，overlap=0x80，先找 `com.Tencent.WCDB.Config.Cipher` 字符串地址
6. 在数据里找指向该字符串的 `{指针,长度}` 对 → 反推 std::string 节点
7. 节点 +0x28 取配置对象指针，对象 +0x88 取 blob 指针/长度
8. blob 与 `CONFIG_XOR_MASK` 循环异或 → 正则找 `x'...'` → 滑窗切 (key, salt) 候选
9. 每个候选用 `verify_enc_key` 对所有已索引 salt 校验，命中即记入 `self.keys[salt] = enc_key_hex`

**三条回退路径**（按成本从低到高）：
- `scan_legacy(pid)`：4.0.x 老版本直接全内存正则找 `x'<key><salt>'` 明文
- `scan_process_passphrase(pid)`：少数 4.1+ 内存里只剩 passphrase，
  每个候选 × 每个 salt 跑 256000 轮 PBKDF2（约 0.1s/次），
  用 `_passphrase_attempts < 64` 做预算保护
- `keys_from_passphrase(hex32, db_storage)`：用户手工填 passphrase 时走这条

**辅助**：
- `collect()`：os.walk 所有 .db，读第 1 页建 `salt → [db 文件]` 索引
- `save(path)`：写 JSON `{相对路径: {enc_key, salt}}`
- 不依赖 key_info.db（注释明说 key_info_data 是加密 protobuf，只用于诊断）

## 5. wx4/decrypt.py —— 页级解密与 WAL 合并

**为什么要快照**：微信运行时独占 .db，直接 Open 会失败或读到不一致页。
`_snapshot()` 把 `xxx.db`、`xxx.db-wal`、`xxx.db-shm` 一起拷到临时目录。

**decrypt_page(enc_key, page, pgno)**：
- IV = page[PAGE_SZ-RESERVE : PAGE_SZ-RESERVE+16]
- pgno==1：body = page[16 : PAGE_SZ-RESERVE]；解密后前面拼回 `SQLite format 3\0`
- 其他页：body = page[0 : PAGE_SZ-RESERVE]
- AES-256-CBC 解密，后面补 80 字节 0（还原成普通 SQLite 文件）

**merge_wal(db_path, wal_path, enc_key)**：
- WAL 头 32 字节明文：magic (0x377f0682/0683)、page_size、两个 salt
- 帧 = 24 字节明文头（pgno, commit_size, salt1, salt2, checksum）+ 4096 加密页
- 只应用 `帧内 salt == 文件头 salt` 且 pgno ≤ commit_size 的帧，避免旧世代覆盖
- 解密后的页直接覆盖写回已解密库，最后 truncate 到 commit_size×PAGE_SZ

**decrypt_all(keys, db_storage, out_dir, progress, check_retries=3, cancel)**：
- 逐库 `decrypt_file` → `quick_check`
- 失败 sleep 0.3s 重试最多 3 次（微信可能正在写页）
- `quick_check` 对 FTS5 库（`*_fts.db`）会误报"SQL logic error"，
  退化为"能读 sqlite_master 即算通过"
- 输出 `{ok:[...], failed:[...], skipped:[...]}`

## 6. wx4/reader.py —— Wx4Data 统一访问层

**库路由**：
| 文件 | 用途 |
|---|---|
| session.db / SessionTable | 会话列表、最后一条消息 |
| contact.db / contact, stranger | 联系人 |
| contact.db / chat_room, chatroom_member | 群与成员 |
| message_N.db / Msg_<md5(username)> | 消息分片（N=0..4） |
| biz_message_N.db | 公众号/服务号消息 |
| media_N.db / VoiceInfo | 语音 SILK blob |
| message_resource.db | 文件原名等资源信息 |

**关键设计**：
- `msg_table_for(username)` = `"Msg_" + md5(username_utf8).hexdigest()`；
  特殊 `local-msg:<md5>` 直接拼表名
- `_name2id(con)` = `select rowid, user_name from Name2Id`（每片库一张映射表）
- `_scan_dbs()`：正则识别 `^message_(\d+)?\.db$` / `^biz_message_(\d+)?\.db$` / `^media_(\d+)?\.db$`；
  忽略 `xxx (1).db` 这种时间戳副本
- 所有连接 `?mode=ro` 只读打开，`row_factory=sqlite3.Row`，
  自定义 `text_factory=sqlite_text`：含 `\x00` 的字节原样保留（不做错误解码，避免破坏媒体身份）
- `_load_contacts()`：contact + stranger 两张表合并；容错处理列名差异（username/user_name）
- `_load_rooms()`：chat_room.id→username，chatroom_member 反查成员 username 列表

**消息模型 `_build_msg`**：
```
local_id, server_id(转str防JS精度丢失), shard,
type, raw_type, type_name,
create_time(unix秒), time_str,
sender_wxid, sender(显示名), avatar_url, is_sender,
content, packed_hex,
kind(由 _describe 派生), text, extra
```

**消息读取 `messages(username, limit, start, end, ascending)`**：
- 跨所有 message_N.db 分片找表，片内 `order by sort_seq asc, local_id asc`
- Python 侧按 (create_time, shard, local_id) 归并排序
- start/end 是 unix 秒，在 Python 侧过滤
- ascending=True 时 `out = out[-limit:]`（最近 N 条）；False 时 `out[:limit]`

**类型识别**：
- `TYPE_NAMES`：1 文本 / 3 图片 / 34 语音 / 43 视频 / 47 表情 / 48 位置 / 49 应用消息 / 10000,10002 系统消息…
- `normalize_local_type(t)`：4.x 的 local_type 可能是 `(subtype << 32) | base`，
  高 32 位是 appmsg 子类型
- `APPMSG_SUBTYPE`：5 链接 / 6 文件 / 7 合并转发 / 9 小程序 / 19/20 聊天记录 / 57 引用 / 2000 转账 / 2001 红包…
- `decode_content(message_content, compress_content)`：
  若 blob 前 4 字节是 `\x28\xb5\x2f\xfd`（zstd magic），用 zstandard 解压（max 4MB）；
  否则按 UTF-8 解；兼容"短容器头 + 明文 + \x01\x00 尾"的裸文本
- `_describe(msg)` 派生 `kind`：text/image/video/voice/emoji/card/location/voip/system/quote/miniprogram/file/appmsg…
- 群消息去头：content 形如 `wxid_xxx:\n真实正文`，仅当 head 是合法 wxid/已知成员时才剥掉

**会话列表增强 `_retained_sessions`**：
- 不只信 SessionTable，还扫所有片库的 `Msg_<md5>` 表，发现已不在会话列表但有消息的"孤儿会话"
- 取该表最新一条消息做摘要，自动归类为 `local-msg:<table>`

**语音 `voice_blob(session, server_id)`**：
- 先 Name2Id 查会话 rowid，再 `select voice_data from VoiceInfo where chat_name_id=? and svr_id=?`
- 联系人被删导致 Name2Id 缺失时，退化为按 svr_id 全局找，**仅当所有匹配 blob 一致才返回**（防错配）

## 7. wx4/media.py —— 图片/语音/视频/文件

**.dat 图片三代格式**：
- 老 V1：全文件单字节 XOR（256 种 key 暴力猜）
- V1（签名 `07 08 56 31 08 07`）：前 N 字节固定 AES-128-ECB，key = md5("0")[:16]
- V2（签名 `07 08 56 32 08 07`）：AES 前缀用**账号级 key**，尾部再单字节 XOR
- V4 头：15 字节（6 字节签名 + aes_size(4LE) + xor_size(4LE) + flag(1)），
  AES 段按 16 字节 PKCS#7 对齐

**decode_dat(data, aes_key, xor_key)**：
1. 已是 jpg/png/gif/webp/bmp/wxgf 直接返回
2. 无签名 → 256 种单字节 XOR 暴力
3. 有签名 → AES-ECB 解前缀，用 PKCS#7 去填充，校验明文长度 == aes_size
4. XOR 尾用已知图片结尾（`\xff\xd9` / `IEND\xaeB\`\x82`）反推单字节 key
5. 拼接 prefix + 中段 + 异或尾

**账号图片密钥扫描 `find_dat_aes_key`**：
- 从 `.dat` 文件读前 15 字节头 + AES 密文段做"探针"
- 在 Weixin.exe 进程内存里枚举候选 16 字节 key（字符串、宽字符串、protobuf 内嵌字段）
- 每个候选用 AES-ECB 解密探针，检查解出的前 16 字节是否是图片 magic
- 限时 30s，多进程按比例分配时间；优先扫私有可写堆（0x20000 MEM_PRIVATE）

**图片定位 `export_images`**：
- 会话附件目录 = `msg/attach/<md5(username)>/`
- 索引所有 `.dat` 文件名（去扩展名）
- 从消息 content / packed_hex 正则抓 32 位 md5
- 查 `<md5>.dat` / `<md5>_h.dat`（缩略图）/ `<md5>_t.dat`
- 解出 → 写 `img_<时间>_<md5前8>.<ext>`；解不出且 copy_dat=True → 原样复制 .dat

**语音 `export_voice`**：
- 从 `VoiceInfo.voice_data` 取 SILK blob
- 写 `voice_<时间>_<server_id>.silk`
- 上层 `core/media_codec.py` 用 pysilk-mod 转 WAV（README 明确"语音在本机转 WAV，不在线转码"）

**视频/文件 `copy_plain_media`**：
- `msg/video/` 和 `msg/file/` 下是明文，整体 shutil.copy2 到输出目录

## 8. wx4/forward.py —— 合并转发

- 入口 `build_forward(data, parent, limit=5000, depth=0, budget=[5000])`
- 解析 `record>datalist>dataitem[]`
- datatype 映射：1 文本 / 2 图片 / 3 语音 / 4 视频 / 5 链接 / 6 位置 / 8 文件 / 17 聊天记录 / 19 小程序
- **深度 ≤ 6、总条数 ≤ 5000 预算**，超限标记 `truncated`
- payload > 16MB 直接放弃逐条解析，只保留标题
- 嵌套 `recordxml` 递归 `build_forward(depth+1)`
- 每条子消息构造成和普通消息同构的 dict（带 `_forward_id`），前端可统一渲染

## 9. wx4/export.py —— 四种基础格式

| 函数 | 输出 | 特点 |
|---|---|---|
| `export_txt` | `.txt` | `[时间] 发送者\n正文\n\n`；附件行 `[附件] a.jpg ; b.silk` |
| `export_csv` | `.csv` | utf-8-sig（Excel 友好），列：时间/会话/发送者/是否我/类型/内容/server_id/local_id/分片 |
| `export_json` | `.json` | `{session, display, wxid, exported_at, count, messages[]}`；bytes 转 hex |
| `export_html` | `.html` | 内联 CSS/JS，气泡布局（我右绿、他人左白），搜索框、时间切换、lazy-load 头像 |
| `export_index` | `index.html` | 会话列表索引页 |

`export_all(data, out_dir, fmt, sessions, media, copy_dat, aes_key)`：
- 文件名 = `<safe_name(显示名)>_<username前24>.ext`
- media=True 时先 `media.export_session_media`，再**重新取一遍 messages**
  （因为采集媒体会往 msgs 的 extra 里写路径）

## 10. core/excel_export.py —— XLSX

- 用 **xlsxwriter**，`constant_memory=True`（流式，不驻留全部行）
- 单 sheet 上限 1,048,576 行，超限自动新建 `聊天记录_N`
- 长字符串按 32700 字符切多段，第 10 列写 `2/5` 这种分段号
- 10 列：时间 / 会话 / 发送者 / 发送者UID / 消息类型 / 内容 / 消息ID / 附件路径 / 资源说明 / 内容分段
- 全部 `write_string`，关闭 `strings_to_formulas`/`strings_to_urls`（防止 `=cmd|...` 这种公式注入）
- `use_zip64()` 支持 >4GB
- 每 200 行回调一次 progress；每行开头 `cancel()`

## 11. 其他 core/ 模块（按文件名推断）

| 文件 | 职责 |
|---|---|
| service.py | pywebview js_api 类，前端所有调用入口 |
| exporting.py | 后台导出任务队列、进度、取消、任务记录持久化 |
| export_options.py | 导出选项（跳过图片/视频/语音/文件、快速模式、系统消息、头像） |
| archive_packaging.py | 导出后打 ZIP，可选 AES-256 加密 + 密码记忆 |
| account_exporting.py / account_assets.py | 单账号生命周期管理 |
| media_codec.py | SILK→WAV（pysilk-mod）、ffmpeg 抽帧/转码 |
| media_preview.py / image_recovery.py | 图片预览、失败重试补读 |
| avatars.py / sticker_cache.py | 头像下载/缓存、表情包缓存 |
| sns_codec.py | 朋友圈数据解析（1.2.7 新增朋友圈导出） |
| storage.py | 本地配置/快照/缓存 |
| online.py / online_protocol.py / publisher_cloud.py | 软件公告、更新检查（不是微信在线） |
| demo.py | 虚构演示数据 |
| selfcheck.py / diagnostics.py | 启动自检、错误诊断 |
| themes.py / window_*.py | 8 套主题色、窗口边框/状态记忆 |

## 12. frontend/ —— React 19 SPA

- Vite 7 + TypeScript 5.9 + Tailwind 4
- UI 库：Radix UI（avatar/dialog/dropdown/popover/scroll-area/tooltip…）+ lucide-react 图标
- 动画：framer-motion / motion
- 日期：date-fns + react-day-picker（时间范围选择）
- 渲染 Markdown：react-markdown + remark-gfm
- 字体：@fontsource-variable/inter + Geist（README 说鸿蒙字体，可能是打包时换的）
- 构建产物由 pywebview 加载为本地静态页
