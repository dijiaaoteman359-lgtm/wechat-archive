# Git 首次提交前最终审查

> 时间：2026-11-08

## 阻断发布

| 问题 | 证据 | 建议 |
|------|------|------|
| `_check_pi.py` 含真实 wxid 和路径 | 扫描命中 4 处 | 加入 .gitignore 或删除 |
| `[Copyright Holder]` 占位符未替换 | 根目录 LICENSE | 提交前替换为真实姓名/组织 |

## 必须人工确认

| 问题 | 说明 |
|------|------|
| wechatauto/ 进程内存读取机制 | Apache-2.0 只解决代码许可证，不解决"读取微信进程内存提取密钥"的法律合规性。不同地区法律定性不同。 |
| `export.py.bak` 备份文件 | .gitignore 已排除 *.bak，但确认不会误提交 |
| `安装依赖.bat`、`一键导出.bat`、`使用说明.txt` | 未检查内容，需确认无硬编码路径 |
| `NOTICE.txt` | 根目录有 NOTICE.txt，内容未检查 |

## 建议修复

| 问题 | 建议 |
|------|------|
| .gitignore 缺少 `_check_pi.py` | 添加 `_check_pi.py` |
| requirements.txt 版本宽松 | 已验证环境为 xlsxwriter 3.3.0、zstandard 0.25.0，可固定版本 |

## 已通过检查

| 项目 | 证据 |
|------|------|
| MIT LICENSE 存在 | 根目录 LICENSE，标准全文 |
| wechatauto/LICENSE 保留 Apache-2.0 | wechatauto/LICENSE 11558 字节 |
| README 区分两种许可证 | README 许可证章节 |
| 隐私脱敏（analysis/、README、源码） | 扫描无 wxid/群号/真实昵称残留 |
| .gitignore 覆盖导出结果、db、缓存、bak | .gitignore 内容确认 |
| requirements.txt 完整 | xlsxwriter、zstandard |
