# v1.1 发布前检查

> 时间：2026-11-08

## 一、文档状态

| 文件 | 状态 |
|------|------|
| README.md | ✅ 已更新，含 v1.1 搜索功能和实测数据 |
| CHANGELOG.md | ✅ 新增 |
| requirements.txt | ✅ 正确（xlsxwriter, zstandard） |
| analysis/ | ✅ 保留所有技术研究记录 |

## 二、隐私和安全风险

发布前需要注意的文件：

| 文件/目录 | 风险 | 建议 |
|-----------|------|------|
| `导出结果/` | 含真实聊天记录和媒体文件 | **必须加入 .gitignore，不要提交** |
| `_test_media.py` / `_test_file_archive.py` | 可能含真实路径 | 检查后确认无硬编码密钥 |
| `analysis/*.md` | 技术报告，含 wxid | 公开前脱敏 wxid |
| `export.py.bak` | 备份文件 | 可提交或不提交 |

## 三、建议 .gitignore

```
导出结果/
__pycache__/
*.pyc
_test_xlsx/
_test_search_out*.html
```

## 四、Git 建议

当前项目未初始化 Git。建议：
```
git init
git add .
git commit -m "v1.1: 微信导出+搜索"
git tag v1.1.0
```

提交前确认 `导出结果/` 已被忽略。

## 五、实测数据确认

- 跨会话搜索：300,987 条 / 199 会话 / 539 命中 / 41.5 秒 ✅
- 单会话搜索：75,939 条 / 104 命中 / 15.5 秒 ✅
- XLSX 导出：11 项测试通过 ✅
- 文件归档：15 项测试通过 ✅
- 视频归档：129 个 mp4 成功复制 ✅
