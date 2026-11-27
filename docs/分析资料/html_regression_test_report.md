# HTML 导出回归测试报告

> 时间：2026-11-08

## 原有覆盖

此前无独立 HTML 导出测试。render_html() 在 export.py 中，仅通过真实环境验收验证过。

## 新增测试

新增文件 `_test_html.py`，11 项测试：

| 测试 | 验证内容 |
|------|---------|
| 1 HTML生成 | 文件正常生成 |
| 2a-2d 基本结构 | html/head/body/charset |
| 3a-3b 消息内容 | 正文和发送者正确显示 |
| 4a-4b HTML转义 | `<script>` 被转义为实体 |
| 5a 视频相对路径 | media_map 中 src 正确写入 |
| 6 目录可复制 | 相对路径可随目录移动 |

## 测试结果

11 passed, 0 failed。

## 未发现业务代码问题

## 未覆盖场景

- 文件附件（kind=file）的下载链接和缺失提示
- 索引页 index.html 结构
- TXT/CSV/JSON 导出格式
