# 媒体归档现状分析与差距表

> 本轮只做分析，不改代码。所有结论基于 `wechatauto/db.py`、`export.py` 源码和本机磁盘实测，不参考 Moect 实现。

## 0. 已确认的事实（源码/磁盘实测）

### 0.1 消息类型码（`db.py:70-82` MSG_TYPE_NAMES）

| local_type | 显示名 | 备注 |
|---|---|---|
| 1 | 文本 | |
| 3 | 图片 | |
| 34 | 语音 | |
| 43 | 视频 | |
| 47 | 动画表情 | 旧版 |
| 48 | 位置 | |
| 49 | 文件/链接/卡片 | 普通文件、链接卡片、合并转发共用此码 |
| 50 | 音视频通话 | |
| 10000 | 系统消息 | |
| 11000 | 动画表情 | 4.x 新版（复合码低 32 位出现） |
| 8594229559345 | 红包 | |

### 0.2 消息 dict 现状（`get_messages` 返回，`db.py:2224`）

```
local_id, type, sender_id, sender_username, create_time, content, sort_seq, shard
```

**关键缺口**：`content` 已经过 `_friendly_content()` 清洗成纯文本字符串，原始 XML / `packed_info_data` / `server_id` / `source` / `compress_content` **全部丢失**。也就是说 export.py 当前拿到的 `msgs` 列表里，媒体消息只剩 `"[图片 md5=xxxx]"` 这种字符串，没有任何能定位磁盘文件的字段。

### 0.3 db.py 已有的媒体专用查询（但 export.py 一行都没调用）

| 方法 | 行号 | 用途 |
|---|---|---|
| `get_image_rows(user, limit)` | 1994 | 返回 local_type=3 的原始行，含 `packed_info`（bytes，内含 md5 XML）和 `content` |
| `get_voice_rows(user, limit, local_id)` | 1933 | 返回 local_type=34，额外带 `download_status` |
| `get_message_row(user, local_id, local_type, shard)` | 2077 | 按 local_id+shard 取单行完整原始字段（content/source/packed_info/compress_content） |
| `get_message_rows_for_media(user, local_id)` | 2041 | 跨分片同号多行，供路由类型 |
| `_find_media_rows(user, types)` | 2150 | 按类型集合列出全部媒体 local_id |

### 0.4 磁盘目录实测（本机 `D:\微信数据\xwechat_files\<wxid>_xxx\`）

```
msg/
  attach/<chat_md5>/<YYYY-MM>/
      Img/
          <md5>.dat        原图（加密容器，16 字节头：07 08 56 32 ...）
          <md5>_t.dat      缩略图（同格式）
      Rec/<hash>/
          Img/             收到的图片（同 .dat 格式）
          V/               收到的视频
          F/<N>/           收到的文件（原始文件名！）
          Dat/<N>/         待确认（实测一个文件头是 <p>...XML，不是音频）
  file/<YYYY-MM>/
      <原始文件名>.<ext>   发送的文件（明文，直接可读）
  video/<YYYY-MM>/
      <md5>.mp4           视频（明文 MP4，ftypmp42 头，可直接播）
      <md5>_thumb.jpg     视频封面（明文 JPEG，FF D8 FF E0 头）
resource/
  <n>_<a>_<b>             自定义表情（6 个文件，无扩展名）
```

**chat_md5 已知对应关系**：`db._build_md5_index()` 能把会话 username 映射到 32 位 md5（即 `Msg_<md5>` 表名），attach 子目录名就是这个 md5。

---

## 1. 五类资源逐项分析

### 1.1 图片（local_type=3）

| 项 | 结论 | 置信度 |
|---|---|---|
| 数据库字段 | `packed_info_data`（bytes，XML 含 `md5="32hex"`）、`message_content`（bytes，XML） | 已确认 |
| 现有 content 文本 | `[图片 md5=<hex>]`（`_friendly_content` 2252 行正则提取） | 已确认 |
| 磁盘路径 | `msg/attach/<chat_md5>/<YYYY-MM>/Img/<md5>.dat`（原图）+ `<md5>_t.dat`（缩略图） | 已确认 |
| 能否直接读 | **不能**。.dat 头是 `07 08 56 32 08 07`，不是 JPEG(`FFD8FF`) 也不是 PNG(`89504E47`)，是 4.x 新加密容器 | 已确认 |
| 解码/转码 | **需要逆向 4.x .dat 格式**。3.x 是 XOR 0xAB 单字节，4.x 头完全不同，可能是 zstd 压缩 + XOR，或 AES。本轮未逆向 | 待验证 |
| 现有 HTML | 只显示 `[图片]` 文字气泡，无图 | 已确认 |
| 需要新增 | `exporters/media_locator.py`：md5 → 磁盘路径；`exporters/image_decrypt.py`：.dat → jpg/png | 待开发 |
| 异常 | ①只发缩略图没原图 ②已被微信清理的图片（.dat 不存在） ③头像/表情包在别处 ④同一 md5 多月份目录 | |
| 虚构测试 | 造一个假的 .dat 文件 + 假 md5，验证路径拼接和缺文件时降级为占位 | |

### 1.2 动画表情（local_type=47 / 11000）

| 项 | 结论 | 置信度 |
|---|---|---|
| 数据库字段 | content 常为空（`_msg_row_to_dict` 2202 行补 `[动画表情]`）；packed_info 含表情 md5 / cdnurl | 部分确认 |
| 磁盘路径 | `msg/attach/<md5>/<YYYY-MM>/Img/<md5>.dat`（和图片同位置，静态表情）；动态表情可能在 `resource/` 或 CDN 未下载 | 待验证 |
| 能否直接读 | 同图片，.dat 加密 | 待验证 |
| 解码 | 同图片 | 待验证 |
| 现有 HTML | 显示 `[动画表情]` 文字 | 已确认 |
| 需要新增 | 复用图片解密；动态 gif 表情可能需特殊后缀 | |
| 异常 | ①付费表情/商店表情从未下载到本地 ②群表情引用的是 CDN url ③11000 新码和 47 老码路径可能不同 | |
| 虚构测试 | 造 type=47 和 type=11000 两类假消息 | |

### 1.3 语音（local_type=34）

| 项 | 结论 | 置信度 |
|---|---|---|
| 数据库字段 | `download_status`（0/1 表示是否已下载）；`message_content` 里通常是空或时长文本 | 已确认 |
| 磁盘路径 | 实测 `Rec/<hash>/Dat/<N>/<文件>`，但抽样一个文件头是 `<p>...` XML，**不是音频**。真正的 silk/amr 路径本轮未定位到 | 待验证 |
| 能否直接读 | 微信 3.x 是 silk 格式，需 silk→mp3 转码；4.x 路径和编码待查 | 待验证 |
| 解码 | 需要 silk 解码器（`silk-v3-decoder` 命令行） | 待验证 |
| 现有 HTML | 显示 `[语音]` 文字 | 已确认 |
| 需要新增 | ①找到真实语音文件路径 ②silk 转码 ③HTML `<audio>` 标签 | |
| 异常 | ①未下载（download_status=0）②语音时长 0 ③撤回的语音 | |
| 虚构测试 | 造假 download_status=1/0 两种；用假 .silk 文件测路径拼接 | |

### 1.4 视频（local_type=43）

| 项 | 结论 | 置信度 |
|---|---|---|
| 数据库字段 | content 通常为空或 `[视频]`；md5 在 packed_info 里 | 已确认 |
| 磁盘路径 | `msg/video/<YYYY-MM>/<md5>.mp4` + `<md5>_thumb.jpg` | 已确认 |
| 能否直接读 | **能！** MP4 头是标准 `ftypmp42`，封面是标准 JPEG。无需解密 | 已确认 |
| 解码 | 不需要 | 已确认 |
| 现有 HTML | 显示 `[视频]` 文字 | 已确认 |
| 需要新增 | md5 → 路径映射；HTML `<video>` 标签引用相对路径 | |
| 异常 | ①未下载完整（只有 thumb 没有 mp4）②撤回的视频 ③路径按月份分桶，md5 在哪个月需根据 create_time 推 | |
| 虚构测试 | 造假 mp4 + 假 thumb，验证月份路径拼接 | |

### 1.5 普通文件（local_type=49，非链接卡片）

| 项 | 结论 | 置信度 |
|---|---|---|
| 数据库字段 | content XML 含 `<title>`、`<filename>`、`<md5>` 等；49 还混入链接卡片和合并转发，需区分 | 已确认 |
| 磁盘路径 | `msg/file/<YYYY-MM>/<原始文件名>`（明文，原始文件名保留）；收到的文件在 `attach/<md5>/<YYYY-MM>/Rec/<hash>/F/<N>/<原始文件名>` | 已确认 |
| 能否直接读 | **能！** 直接是原文件，可复制 | 已确认 |
| 解码 | 不需要 | 已确认 |
| 现有 HTML | 显示 content XML 文本（没解析 title/filename） | 已确认 |
| 需要新增 | ①从 XML 区分"文件消息"vs"链接卡片" ②提取文件名 ③复制到导出目录 `media/files/` | |
| 异常 | ①同名文件覆盖 ②大文件（几百 MB）③已被微信清理 ④49 类型里大量是链接卡片不是文件 | |
| 虚构测试 | 造假 XML，验证只挑出真正的文件消息 | |

---

## 2. 现有 HTML 如何展示（`export.py:204-220`）

```python
parts.append('...<div class="bubble">%s</div>...' % (
    esc(m.get("content", "")) or '<span class="ty">[%s]</span>' % esc(m.get("type","")),
    ... esc(m.get("type","")) ...))
```

就是把 content 字符串 HTML 转义后塞进气泡。所有媒体消息都退化成 `[图片]`/`[动画表情]`/`[语音]`/`[视频]`/`[文件/链接/卡片]` 这种灰色文字。**没有任何 `<img>`/`<video>`/`<audio>`/文件链接。**

---

## 3. 差距表

| 资源 | DB 字段够用？ | 磁盘路径已知？ | 文件需解密？ | 实现难度 | 用户价值 | 依赖 |
|---|---|---|---|---|---|---|
| **视频** | 半（需 packed_info md5） | ✅ `msg/video/<月>/<md5>.mp4` | 否 | **低** | 高 | 先做 |
| **普通文件** | 半（需解析 XML） | ✅ `msg/file/<月>/<原名>` | 否 | **低** | 高 | 先做 |
| **图片缩略图** | 半 | ✅ Img/`<md5>_t.dat` | **是（4.x 未知）** | 高 | 高 | 需先逆 .dat |
| **图片原图** | 半 | ✅ Img/`<md5>.dat` | 同上 | 高 | 中（缩略图够用） | 同 .dat |
| **语音** | 半（download_status） | ❌ 真实路径未定位 | silk 转码 | **很高** | 中 | 需先定位路径 |
| **动画表情** | 差 | 部分同图片 | 同图片 | 高 | 低 | 跟图片 |

---

## 4. 分阶段实施建议

### 阶段 A：零解密、立刻见效（1-2 天）
- **视频归档**：md5 → `msg/video/<YYYY-MM>/<md5>.mp4` + thumb.jpg，复制到导出目录 `media/video/`，HTML 改 `<video controls poster=...>`
- **普通文件归档**：解析 type=49 的 XML，挑出真文件消息，按 `msg/file/<月>/<原名>` 或 `Rec/<hash>/F/<n>/` 复制，HTML 改成下载链接
- **风险最低**：不动加密、不动 db.py，只新增 `exporters/media_*` 模块，export.py 在 render_html 前做一次媒体路径解析表

### 阶段 B：逆向 4.x 图片 .dat（2-4 天）
- 拿几个 `.dat` 文件对比 JPEG/PNG 头，暴力试 XOR key（3.x 是 0xAB，4.x 头 `07 08 56 32` → 目标 JPEG `FF D8 FF`，异或得 `F8 D0 CC`，不恒定 → 不是单字节 XOR）
- 可能是 zstd 容器（db.py 里已有 zstd 解压代码 `_zstd_decompress`）
- 解密后做缩略图内嵌 HTML（`<img src="media/img/xxx.jpg">`），原图按需复制
- 动画表情复用同一路径

### 阶段 C：语音（不确定能否成）
- 先在磁盘上找真正的 silk/amr 文件（不是 Dat/0/0 那个 XML）
- 找到后用 `silk-v3-decoder` 转 mp3
- 如果 4.x 语音路径完全变了或加密，可能要放弃，保留 `[语音时长]` 占位即可

### 阶段 D：XLSX 媒体列
- 在 xlsx_exporter 里加两列：`媒体路径`、`媒体类型`（现在那两列恒为空）
- 依赖 A/B 完成后才有值

---

## 5. 明确的红线与不做的事

- 不做内存扫描、不做密钥提取（现有 db.py 已解决）
- 不复制 Moect GPL 代码
- .dat 逆不出来就降级为占位，不硬上
- 未下载到本地的媒体（download_status=0、文件不存在）→ HTML 显示灰色占位"[未下载]"，不报错
- 不改 wechatauto/db.py（除非证明 get_messages 不带 packed_info 真的没法做——但 get_message_row 已存在，可以按 local_id+shard 回查）

---

## 6. 待验证事项（下一步开发前要做的小实验）

1. 拿一个图片消息，用 `get_message_row` 取 packed_info，正则出 md5，看 md5 是否真的等于 `Img/` 目录里的文件名
2. 用 create_time 推 `YYYY-MM`，验证月份目录是否对得上
3. 抽 3-5 个 `.dat` 文件试 zstd 解压，失败再试 XOR
4. 用 get_voice_rows 取一个语音 local_id，再 get_message_row 看 content 长啥样，反推磁盘路径
5. type=49 的 content XML 样本，确认文件消息和链接卡片的区分标签

---

**结论**：视频和普通文件是"已经躺在磁盘上、明文、可直接复制"的低 hanging fruit，建议阶段 A 立刻做。图片需要先逆 4.x .dat 容器。语音路径还没找到，先放最后。
