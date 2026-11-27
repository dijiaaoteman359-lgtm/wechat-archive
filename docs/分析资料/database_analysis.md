# Moect 数据库与存储分析

> 微信 4.x（xwechat_files）的本地数据组织、加密方式、表结构、媒体文件布局。

## 1. 数据目录总览

```
xwechat_files\
├─ all_users\
│   └─ login\<wxid>\key_info.db          # 登录账号列表（key_info_data 是加密 protobuf，不能直接当密钥）
└─ <wxid>_<4位hex>\                      # 例：wxid_example_xxx
    ├─ db_storage\
    │   ├─ message_0.db .. message_4.db   # 消息分片
    │   ├─ biz_message_0.db ..           # 公众号/服务号
    │   ├─ contact.db                     # 联系人/群/群成员
    │   ├─ session.db                     # 会话列表
    │   ├─ media_0.db .. media_N.db       # 语音 VoiceInfo
    │   ├─ message_resource.db            # 文件原名等
    │   ├─ sns.db                        # 朋友圈
    │   ├─ favorite.db                   # 收藏
    │   └─ *_fts.db                      # FTS5 全文索引（虚拟表）
    └─ msg\
        ├─ attach\<md5(username)>\       # 图片 .dat（含 _h 缩略图、_t）
        ├─ video\                         # 视频 mp4（明文）
        ├─ file\                          # 文件（明文）
        └─ ...
```

## 2. 加密层

### 2.1 数据库层：SQLCipher 4

| 参数 | 值 |
|---|---|
| 页大小 | 4096 |
| KDF | PBKDF2-HMAC-SHA512 |
| KDF 迭代 | 256000 |
| 派生密钥长度 | 32 字节（AES-256） |
| HMAC | HMAC-SHA512 |
| mac_key 派生 | PBKDF2(enc_key, salt XOR 0x3A, 2) |
| 每页保留区 | 80 字节 = IV(16) + HMAC(64) |
| 第 1 页 | 前 16 字节 salt 明文，其余加密 |

- 密钥来源：Weixin.exe 进程内存中的 `com.Tencent.WCDB.Config.Cipher` 对象
  （XOR 掩码异或后还原 `x'<64hex key><32hex salt>'` 字面量）
- **每个库的 salt 是文件头前 16 字节**；同一个账号下不同库 salt 可能不同
- 校验：用第 1 页尾部 64 字节 HMAC-SHA512 比对，命中即认这个 salt→enc_key
- WAL 文件（`-wal`）：32 字节明文头 + N × (24 字节明文帧头 + 4096 加密页)
  解密时按帧内 salt == 文件头 salt 过滤旧世代帧

### 2.2 图片 .dat 层（独立于 DB 加密）

| 代 | 签名 | 加密方式 |
|---|---|---|
| 老版 | 无签名 | 整文件单字节 XOR（0..255 暴力猜） |
| V1 | `07 08 56 31 08 07` | 前 N 字节 AES-128-ECB，key = md5("0")[:16] |
| V2 | `07 08 56 32 08 07` | AES 前缀（账号级 16 字节 key）+ 尾部单字节 XOR |
| V4 头 | 15 字节 | 6B 签名 + aes_size(4LE) + xor_size(4LE) + flag(1)，AES 段 PKCS#7 对齐 |

- 账号图片密钥与 DB 主密钥**不同**，需要再扫一次内存（find_dat_aes_key）
- 校验方式：用真实 .dat 解出的前 16 字节必须是 jpg/png/gif/webp 等 magic

### 2.3 语音

- 存储：`media_N.db.VoiceInfo.voice_data`，blob 是 SILK v3
- 导出后 pysilk-mod 在本机转 WAV（不在线转码）

### 2.4 视频 / 文件

- `msg\video\`、`msg\file\` 下是**明文**，直接拷贝

## 3. 关键表结构

### 3.1 session.db / SessionTable
| 列 | 含义 |
|---|---|
| username | 会话 id（wxid_xxx / xxx@chatroom / gh_xxx） |
| unread_count | 未读数 |
| summary | 最后一条消息摘要 |
| last_timestamp | 最后消息 unix 秒 |
| sort_timestamp | 排序时间 |
| last_msg_sender / last_msg_type | 最后一条消息元数据 |

### 3.2 contact.db
| 表 | 关键列 | 用途 |
|---|---|---|
| contact | username, remark, nick_name, alias, big_head_url, small_head_url, verify_flag, description | 好友 |
| stranger | 同上 | 陌生人/已删联系人 |
| chat_room | id, username | 群 id→群 wxid |
| chatroom_member | room_id, member_id | 群成员（用 id 关联 contact.#id） |

- 显示名优先级：remark > nick_name > alias > username
- 群无昵称时：取前 3 个成员名 + "(N人)"
- 自己（wxid）显示为"我"

### 3.3 message_N.db / Msg_<md5(username)>
每个会话一张表，跨多个 message_N.db 分片：

| 列 | 含义 |
|---|---|
| local_id | 分片内自增 id |
| server_id | 微信服务器消息 id（导出 JSON 时转字符串，防 JS Number 精度丢失） |
| local_type | 消息类型（高 32 位是 appmsg 子类型） |
| sort_seq | 排序序号 |
| real_sender_id | 发送者 rowid（对应本分片 Name2Id） |
| create_time | unix 秒 |
| message_content | 正文（可能是 zstd 压缩 blob） |
| compress_content | 压缩标记/内容 |
| packed_info_data | protobuf 附加信息（含资源 md5/路径） |

- **Name2Id 表**（每分片一张）：`rowid, user_name`
- 群消息正文前带 `wxid:\n` 前缀（已在 reader 里智能剥离）

### 3.4 media_N.db / VoiceInfo
| 列 | 含义 |
|---|---|
| chat_name_id | 会话 rowid（Name2Id） |
| svr_id | 消息 server_id |
| voice_data | SILK blob |
| create_time | 时间 |

### 3.5 message_resource.db
- 文件原名、附件路径等元数据（Moect 在 Excel "资源说明"列里用到）

## 4. 消息类型识别

### 4.1 base type（local_type 低 32 位）
| type | 含义 | kind |
|---|---|---|
| 1 | 文本 | text |
| 3 | 图片 | image |
| 34 | 语音 | voice |
| 42 | 名片 | card |
| 43 | 视频 | video |
| 47 | 动画表情 | emoji |
| 48 | 位置 | location |
| 49 | 应用消息（appmsg） | 见子类型 |
| 50 | 音视频通话 | voip |
| 62 | 小视频 | video |
| 10000 / 10002 | 系统消息 | system |

### 4.2 appmsg 子类型（type=49，高 32 位）
| subtype | 含义 |
|---|---|
| 5 | 链接 |
| 6 | 文件 |
| 7 | 合并转发（聊天记录） |
| 9 / 33 / 36 | 小程序 |
| 19 / 20 | 聊天记录 |
| 57 | 引用回复 |
| 2000 | 转账 |
| 2001 / 2003 | 红包 |
| 87 | 群公告 |

## 5. 数据流向

```
Weixin.exe 内存
   │  (KeyExtractor)
   ▼
salt_hex → enc_key_hex   (JSON 缓存)
   │
   ▼
解密快照 (.db 明文副本, 含 WAL 合并)
   │
   ▼
Wx4Data（sqlite3 只读连接池）
   ├─ contacts:    username → {remark, nick, ...}
   ├─ room_members: chatroom → [member_wxid]
   ├─ msg_dbs:     [connection0..N]
   ├─ media_dbs:  [connection0..N]
   │
   ▼
messages(username, start, end, limit)  →  list[dict]
   │
   ├─→ export_html / txt / csv / json
   ├─→ core/excel_export.write_excel（流式）
   ├─→ wx4/media.export_session_media（图片/语音拷贝解密）
   └─→ wx4/forward.build_forward（递归合并转发）
```

## 6. Moect 自己的存储

- `文档\Moect\` 下：配置、任务记录、媒体密钥缓存、快照
- 媒体密钥（.dat AES key）独立缓存，卸载不删
- 导出目录默认 `文档\Moect\exports\<任务名>\`

## 7. 与我们现有实现（wechatauto db.py）的对照

| 维度 | wechatauto-replica | Moect |
|---|---|---|
| 取密钥 | 内存扫 `com.Tencent.WCDB.Config.Cipher` | 同（且多 passphrase 回退、多进程分配时间） |
| DB 解密 | 页级 AES-256-CBC | 同，且做了 WAL 合并 + quick_check 重试 |
| 消息读取 | `Msg_<md5>` 分片，list_message_chats/get_messages | 同，且补了"孤儿会话"扫描、zstd 解压 |
| 联系人 | Name2Id 映射 | 同，且补了 chatroom_member 群成员解析 |
| 图片解密 | 未做（我们现状） | 三代 .dat 全解，账号 key 内存扫描 |
| 语音 | 未做 | SILK blob 取出，pysilk-mod 转 WAV |
| 视频/文件 | 未做 | 明文目录整体拷贝 |
| 合并转发 | 未做 | bounded 递归（深度6/5000条预算） |
| Excel | 无 | xlsxwriter 流式多 sheet |
| 演示数据 | 无 | 自带虚构数据 demo.py |
