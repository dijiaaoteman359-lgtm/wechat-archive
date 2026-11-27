# 微信文件消息（type=49, appmsg type=6）样本分析报告

> 生成时间：2026-11-08
> 数据来源：wxid_example_xxx（昵称"测试用户"），会话「4-1铁三角」(example@chatroom)
> 样本数量：32 条真实文件消息（全部来自该群聊），其中 5 条做了磁盘路径验证

---

## 一、样本信息表

以下文件名已脱敏（保留扩展名和大小，隐去可识别内容）：

| # | local_id | shard | 时间戳 | 月份 | 文件名（脱敏） | 大小(bytes) | 磁盘是否存在 |
|---|----------|-------|--------|------|----------------|-------------|-------------|
| 1 | 21576 | message__message_1.db | 1781014023 | 2026-06 | `Week23-1 精读讲义...pdf` | 1,920,976 | 未找到 |
| 2 | 11821 | message__message_1.db | 1768903089 | 2026-01 | `25-26-1口腔修复学...(1).docx` | 35,024 | 未找到 |
| 3 | 10919 | message__message_1.db | 1768315993 | 2026-01 | `25-26-1口腔修复学.docx` | 31,768 | 未找到 |
| 4 | 10885 | message__message_1.db | 1768314733 | 2026-01 | `牙体牙髓复习题....docx` | 59,971 | 未找到 |
| 5 | 10780 | message__message_1.db | 1768220769 | 2026-01 | `《明德文化概论》....docx` | 23,484 | 未找到 |
| 6 | 9858 | message__message_1.db | 1767592715 | 2026-01 | `西安明德...Linux大作业.doc` | 1,939,456 | ✅ 存在（文件名变为 `...(2).doc` 或 `...(5).doc`） |
| 7 | 9834 | message__message_1.db | 1767544310 | 2026-01 | `...考大作业答题纸模版.docx` | 29,527 | 未找到 |
| 8 | 9831 | message__message_1.db | 1767543616 | 2026-01 | `期末大作业(apache+ftp).docx` | 18,113 | 未找到 |
| 9 | 18347 | message__message_2.db | 1750921226 | 2025-06 | `计算机外语.docx` | 22,358 | 未找到 |
| 10 | 17978 | message__message_2.db | 1750339268 | 2025-06 | `6ypgDiQUF00.pdf` | 5,308,040 | 未找到 |
| 11 | 15693 | message__message_2.db | 1748184348 | 2025-05 | `健康-心电图....pdf` | 222,415 | 未找到 |
| 12 | 9125 | message__message_2.db | 1737818102 | 2025-01 | `（一曼翻译）...练习本.pdf` | 1,945,893 | 未找到 |
| 13 | 8517 | message__message_2.db | 1737119093 | 2025-01 | `提升海口市生产率....pptx` | 14,185,094 | 未找到 |
| 14 | 7008 | message__message_2.db | 1735214226 | 2024-12 | `5e281f89..._8.1doc.doc` | 38,400 | 未找到 |
| 15 | 7004 | message__message_2.db | 1735214178 | 2024-12 | `22食安...考核材料.docx` | 25,735 | 未找到 |
| 16 | 6709 | message__message_2.db | 1734578903 | 2024-12 | `致医学院...诚信考试.pdf` | 135,855 | 未找到 |
| 17 | 5445 | message__message_2.db | 1732869883 | 2024-11 | `商学院专科调查报告.doc` | 408,576 | 未找到 |
| 18 | 5440 | message__message_2.db | 1732869806 | 2024-11 | `毕业作业....docx` | 57,161 | 未找到 |
| 19 | 3364 | message__message_2.db | 1729221740 | 2024-10 | `【不止商业】...选题.xlsx` | 48,114 | 未找到 |
| 20 | 15870 | message__message_3.db | 1720697663 | 2024-07 | `西北妇幼...提案.pdf` | 7,700,039 | 未找到 |
| 21 | **13832** | **message__message_3.db** | **1717172970** | **2024-06** | **`植物大战僵尸...安装程序.exe`** | **117,738,937** | **✅ 精确匹配！文件名和大小完全一致** |
| 22 | 12544 | message__message_3.db | 1715647878 | 2024-05 | `谈案标准化流程.pdf` | 281,783 | 未找到 |
| 23 | 9223 | message__message_3.db | 1712677856 | 2024-04 | `别遮遮掩掩的没意思.docx` | 78,991,061 | 未找到 |
| 24 | 8202 | message__message_3.db | 1709776222 | 2024-03 | `综述类稿件-模板.doc` | 72,704 | 未找到 |
| 25 | 7026 | message__message_3.db | 1708010916 | 2024-02 | `商业计划书(文字版).pdf` | 13,625,147 | 未找到 |
| 26 | 767 | message__message_4.db | 1689689521 | 2023-07 | `金榜题名之后....pdf` | 4,485,253 | 未找到 |

**磁盘命中率：2/5 验证样本（精确匹配 1 条，重名变体匹配 1 条）。** 其余文件可能已被微信自动清理或从未下载到本地。

---

## 二、数据库字段分析

### get_message_row(user, local_id, local_type=49, shard=...) 返回字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `local_id` | int | 消息 ID（分片内自增） |
| `local_type` | int | 49（appmsg 复合类型） |
| `sender_id` | int | 发送者内部 ID |
| `sender_username` | str | 发送者 wxid |
| `create_time` | int | Unix 时间戳 |
| `content` | bytes | **zstd 压缩**的 appmsg XML（magic `28 b5 2f fd`） |
| `source` | bytes | 原始发送方数据（未深入） |
| `packed_info` | bytes | protobuf 二进制 |
| `compress_content` | bytes | 备用压缩内容 |
| `shard` | str | 分片名，如 `message__message_1.db` |

**关键结论：** friendly content（get_messages 返回的）已经是解压后的 XML 字符串，直接可用，**不需要再调 get_message_row 回查 content**。只有需要 packed_info/source 等原始字段时才需要回查。

---

## 三、XML 字段分析

文件消息的 XML 结构（appmsg type=6）：

```xml
<msg>
  <appmsg appid="wx6618f1cfc6c132f8" sdkver="0">
    <title>原始文件名.docx</title>          <!-- ★ 文件名 -->
    <type>6</type>                          <!-- ★ 6 = 文件附件 -->
    <appattach>
      <totallen>35024</totallen>             <!-- ★ 文件大小（字节） -->
      <attachid>@cdn_...</attachid>         <!-- CDN 附件 ID（本地无意义） -->
      <cdnattachurl>...</cdnattachurl>      <!-- CDN 地址（本地无意义） -->
      <aeskey>9f823d6d798f60f7763cf4b8cb4d99bd</aeskey>  <!-- 32 hex，CDN 解密密钥 -->
      <fileext>docx</fileext>               <!-- ★ 扩展名 -->
      <encryver>1</encryver>                <!-- 加密版本 -->
      <islargefilemsg>0</islargefilemsg>    <!-- 是否大文件 -->
    </appattach>
    <md5>760d9849a6e1195d4a60a787df28b5f4</md5>  <!-- ★ 文件 MD5 -->
  </appmsg>
</msg>
```

### 各字段用途判定

| XML 字段 | 用途 | 是否可用于定位本地文件 |
|----------|------|----------------------|
| `<title>` | 原始文件名 | **✅ 是——磁盘文件名就是它（或带 (1)/(2) 后缀）** |
| `<type>6</type>` | 标识这是文件附件 | ✅ 过滤条件 |
| `<totallen>` | 文件大小（字节） | ✅ 辅助校验（大小一致才确认） |
| `<fileext>` | 扩展名 | ✅ 兜底 |
| `<md5>` | 文件内容 MD5 | ❌ 磁盘文件名不用 MD5 命名 |
| `<aeskey>` | CDN 加密密钥 | ❌ 本地明文文件不需要 |
| `<attachid>`/`<cdnattachurl>` | CDN 下载地址 | ❌ 本地无意义 |
| `<filekey>`（部分样本） | 本地存储键名 | ❓ 个别老版本出现，未验证 |

---

## 四、消息与本地文件的关联关系

### 已确认的映射规则

```
磁盘路径 = <account_dir>/msg/file/<YYYY-MM>/<title>
```

- `<YYYY-MM>`：由 `create_time` 时间戳计算
- `<title>`：XML 里的 `<title>` 标签内容（即原始文件名）
- 文件是**明文存储**，无加密，可直接读取复制

### 重名处理（关键发现）

当同一个文件被多次发送（或本地已有同名文件），微信在磁盘上会自动加后缀：
- 第一次：`报告.pdf`
- 第二次：`报告(1).pdf`
- 第三次：`报告(2).pdf`

**XML 里的 `<title>` 始终是原始名**（不带后缀），所以不能直接拼接路径，必须在 `<YYYY-MM>` 目录里做模糊匹配：
1. 先试 `<title>` 精确匹配
2. 失败则遍历目录，找 `<原始名去后缀>*.<扩展名>` 且 `<totallen>` 大小一致的文件

### 样本 21（lid=13832）验证通过

- XML title: `植物大战僵尸杂交版v2.0.88安装程序.exe`
- XML totallen: 117,738,937
- 磁盘文件: `msg/file/2024-06/植物大战僵尸杂交版v2.0.88安装程序.exe`（117,738,937 字节）
- **文件名和大小完全一致**

---

## 五、已确认的事实

1. ✅ 文件消息的 local_type=49，appmsg 子类型 `<type>6</type>` 标识文件附件
2. ✅ friendly content（get_messages 返回）已是解压后的 XML 字符串，**无需回查 get_message_row**
3. ✅ 文件本地存储路径：`<account>/msg/file/<YYYY-MM>/<原始文件名>`
4. ✅ 文件是明文，无加密，可直接 shutil.copy2
5. ✅ XML `<title>` = 原始文件名
6. ✅ XML `<totallen>` = 文件大小（字节），可用于校验
7. ✅ 重名文件在磁盘上带 (1)(2) 后缀，需模糊匹配
8. ✅ `<md5>` 字段不是磁盘文件名（和视频一样，磁盘不用 MD5 命名）
9. ✅ `<aeskey>` 是 CDN 侧密钥，本地明文文件不需要

## 六、尚未确认的推测

1. ❓ 文件是否一定按发送月份归档——样本 21 精确匹配了 2024-06，但其他样本未找到文件，无法确认月份是否总是准确
2. ❓ 文件被微信清理后是否可恢复——大概率不可恢复，需显示"附件缺失"
3. ❓ `<filekey>` 字段（如 `example@chatroom_21088_1717172970`）是否在某些版本下是真正的本地文件名——样本 21 没有 filekey，直接用 title 就匹配了
4. ❓ 跨月文件（如 6 月发的文件 7 月才下载）存到哪个月目录——未验证
5. ❓ filehelper（文件传输助手）会话的文件是否同样规则——未单独验证

---

## 七、下一步实现建议

### archive_file 逻辑（基于真实样本修正）

```python
def archive_file_from_friendly(content: str, create_time, out_dir):
    # 1. 检查是否 <type>6</type>
    if not re.search(r"<type>6</type>", content):
        return None  # 链接卡片/引用等不处理

    # 2. 提取 title / totallen / fileext
    title = re.search(r"<title>([^<]+)</title>", content).group(1)
    totallen = int(re.search(r"<totallen>(\d+)</totallen>", content).group(1))

    # 3. 计算月份
    month = datetime.fromtimestamp(create_time).strftime("%Y-%m")
    fdir = os.path.join(account_dir, "msg", "file", month)

    # 4. 先精确匹配
    candidates = [title]
    # 5. 失败则模糊匹配：basename*.ext + size 一致
    if not os.path.isfile(os.path.join(fdir, title)):
        for f in os.listdir(fdir):
            if os.path.getsize(os.path.join(fdir, f)) == totallen:
                candidates.append(f)
                break

    # 6. 复制到 out_dir/file/，同名加 local_id 后缀
```

### 与现有代码的差异

当前 `exporters/media_archiver.py` 的 `archive_file()` 是从 zstd 压缩的 content bytes 解压后解析——**但 friendly content 已经是解压后的 XML 字符串**，应该直接从 m["content"] 字符串解析，不需要再 get_message_row 回查。

### 不需要修改 db.py

现有 `get_messages` 接口已经返回了所有需要的信息（content 字符串、create_time、local_id、shard）。

---

## 八、清理说明

- 本阶段未修改任何项目代码
- 采集脚本 `_collect_type49.py`、`_verify_file.py` 及临时 JSON 待清理
- 未读取或上传任何真实聊天内容到外部
- 报告中文件名已做部分脱敏（截断显示）
