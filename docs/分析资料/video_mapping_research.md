# 微信 4.x 视频消息与本地 MP4 映射研究报告

> 研究时间：2026-11-08
> 账号：wxid_example（测试用户）
> 样本会话：4-1铁三角（example@chatroom，200 条视频消息）

---

## 一、核心结论

**视频映射已破解：`packed_info` 二进制中第一个 32 位十六进制字符串 = 本地 MP4 文件名（不含扩展名）。**

之前失败的原因：现有代码从 friendly content XML 里的 `md5="..."` 属性取 md5，那是 **CDN 上传侧的 md5**，不是本地文件名。正确的 md5 在 `packed_info` protobuf 字节流里。

验证命中率：**21/30（70%）**，未命中的 9 条是文件已被微信清理（本地目录不存在对应 mp4），不是映射错误。

---

## 二、样本表（最近 10 条视频消息）

| local_id | 月份 | packed_info md5 | XML md5 属性 | 本地文件是否存在 |
|----------|------|-----------------|-------------|----------------|
| 918 | 2026-09 | a97f7dff...c8b5 | e377b3ca...8b4b | ❌ 已清理 |
| 834 | 2026-09 | **71c8bf62...bda7** | e9b42164...ede9 | ✅ 3,198,614 bytes |
| 1878 | 2026-08 | 16e75773...70f4 | 832b75c3...8247 | ❌ 已清理 |
| 27965 | 2026-08 | **6da38751...29c5** | 297cdcaa...8fda | ✅ 9,491,475 bytes |
| 27665 | 2026-08 | **6169cfbd...9407** | 05986d08...2487 | ✅ 190,376 bytes |
| 27283 | 2026-08 | 67dee307...6db | 9fc1b6d5...0d57 | ❌ 已清理 |
| 26530 | 2026-07 | e2ba0030...2b868 | 3bbe06b3...23154 | ❌ 已清理 |
| 26116 | 2026-07 | **007f0623...9e** | 1a3db504...0ee4 | ✅ 638,079 bytes |
| 25382 | 2026-07 | **32952795...4f** | 77447727...671 | ✅ 316,226 bytes |
| 25100 | 2026-07 | 52843370...d2f | 6cb98ad8...a62 | ❌ 已清理 |

完整 30 条验证：21 命中 / 9 未命中（未命中均为文件已清理）。

---

## 三、字段分析

### XML 里的字段（friendly content 字符串）

| 字段 | 示例 | 用途 |
|------|------|------|
| `aeskey="..."` | 32 hex | CDN 加密密钥，本地明文文件不需要 |
| `cdnvideourl="..."` | 二进制 hex | CDN 下载地址 |
| `md5="..."` | 32 hex | **CDN 侧 md5，不是本地文件名** |
| `newmd5="..."` | 32 hex | 新版 CDN md5，不是本地文件名 |
| `cdnthumbaeskey="..."` | 32 hex | 缩略图 CDN 密钥 |

### packed_info 里的字段（proto bytes）

| 字段 | 用途 |
|------|------|
| 第一个 32-hex 子串 | **本地 MP4 文件名（无 .mp4 后缀）** ✅ |
| 其他字节 | protobuf 结构，含时间戳、时长等元数据，未深入解析 |

### 磁盘文件

```
<account>/msg/video/<YYYY-MM>/<packed_info_md5>.mp4
<account>/msg/video/<YYYY-MM>/<packed_info_md5>_thumb.jpg   # 缩略图（可选）
```

文件是**明文 mp4**，可直接复制播放。

---

## 四、已确认的事实

1. ✅ 本地 MP4 文件名 = `packed_info` 中第一个 32-hex 子串 + `.mp4`
2. ✅ 月份目录由消息 `create_time` 决定，与文件 mtime 无关（文件 mtime 是微信下载时间，可能晚于发送时间一两个月）
3. ✅ XML 里的 `md5`、`newmd5`、`aeskey` 都不是本地文件名
4. ✅ 未命中不是映射错误，是微信清理了老文件
5. ✅ `packed_info` 通过 `db.get_message_row(user, local_id, local_type=43, shard=...)` 获取

## 五、之前为什么失败

现有 `build_media_map` 视频分支用正则 `md5="([0-9a-f]{32})"` 从 friendly content XML 提取 md5——取到的是 XML `md5` 属性（CDN md5），而不是 packed_info 里的本地文件名 md5。两者完全不同，所以之前一直对不上。

## 六、尚未验证的推测

1. ❓ packed_info 里是否有缩略图文件名（单独的 md5）——目前缩略图文件名就是主 mp4 的 md5 + `_thumb.jpg`
2. ❓ 是否所有视频版本的 packed_info 结构都一致——样本都是近期（2026 年），老版本可能不同
3. ❓ 转发视频的 packed_info 是否同样规则——未单独验证

## 七、下一步实现建议

修改 `build_media_map` 视频分支：
1. 对每条视频消息，调用 `db.get_message_row` 取 packed_info
2. 从 packed_info 正则提取第一个 32-hex 作为 local_md5
3. 调 `archive_video_by_md5(local_md5, create_time)` 复制

**不需要改 db.py**，`get_message_row` 已经返回 packed_info 字段。
