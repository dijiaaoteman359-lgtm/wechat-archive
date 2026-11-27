# 视频归档修复验收报告

> 时间：2026-11-08
> 会话：4-1铁三角（75,939 条消息）

## 修改内容

**export.py `build_media_map` 视频分支**：
- 旧逻辑：从 friendly content XML 的 `md5="..."` 属性提取 md5（CDN 侧标识，与本地文件名无关）
- 新逻辑：调 `db.get_message_row(local_type=43, shard=...)` 取 `packed_info`（bytes），用正则 `rb'([0-9a-f]{32})'` 提取第一个 32-hex 子串作为本地 MP4 文件名

## packed_info 确认

- 类型：`bytes`
- 示例：`b'\x08\x0b\x10\x02""B 71c8bf6226808feef21b6b05f35bbda7X\x00'`
- md5 以 ASCII 明文嵌在 protobuf 字段中，正则直接提取即可
- 提取到的 md5 + `.mp4` = `msg/video/<YYYY-MM>/` 下的实际文件名

## 验收数据

| 指标 | 数量 |
|------|------|
| 视频消息总数 | 200 |
| 成功归档（mp4 文件数） | **129** |
| 本地文件缺失（微信已清理） | ~71 |
| 无法解析 packed_info | 0 |
| 复制失败 | 0 |
| HTML `<video>` 标签数 | 384（含 poster 属性匹配） |
| 普通文件归档 | 17（不受影响） |

## 验证

- ✅ 相对路径 `../媒体/4-1铁三角/video/xxx.mp4` 正确
- ✅ 缩略图（`_thumb.jpg`）同步复制
- ✅ 文件归档（17 个 .pdf/.docx 等）不受影响
- ✅ 36 秒完成全会话导出，无崩溃
- ✅ 异常消息被 try/except 跳过，不中断导出

## 已知限制

1. 旧视频（>3 个月）大量被微信清理，命中率约 65%
2. 转发视频的 packed_info 未单独验证
3. 未修改 db.py
