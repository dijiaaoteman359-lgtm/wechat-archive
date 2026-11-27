# 依赖遗漏审计

> 日期：2026-11-08
> 只读分析，未修改任何文件

## 自研代码直接导入的第三方包

| 包名 | 使用位置 | 用途 | requirements.txt |
|------|---------|------|-----------------|
| xlsxwriter | exporters/xlsx_exporter.py | XLSX 导出 | ✅ 已声明 ==3.3.0 |

## wechatauto/ 导入的第三方包

| 包名 | 使用位置 | 用途 | requirements.txt | 必需性 |
|------|---------|------|-----------------|--------|
| cryptography | wechatauto/db.py:41 | SQLCipher 解密 | ❌ 未声明 | **必需**（import 时即加载） |
| colorama | wechatauto/logger.py:4 | 日志彩色输出 | ❌ 未声明 | **必需**（import 时即加载） |
| zstandard | wechatauto/db.py:489（惰性）、exporters/media_archiver.py:20 | zstd 解压长文本和 appmsg | ✅ 已声明 ==0.25.0 | 必需（长文本/文件消息） |

## colorama 详细分析

- 位置：wechatauto/logger.py
- 用途：终端日志颜色（DEBUG/INFO/WARNING/ERROR/CRITICAL）
- 加载方式：`import colorama` + `colorama.init()`，模块级导入
- 缺失影响：wechatauto.logger 无法导入 → WeChatDB 无法导入 → export.py 启动崩溃
- 结论：**启动必需**，即使不用彩色日志也必须安装

## cryptography 详细分析

- 位置：wechatauto/db.py:41
- 用途：SQLCipher 数据库解密（CBC/AES）
- 加载方式：模块级 import
- 缺失影响：export.py --help 即崩溃
- 结论：**启动必需**

## zstandard 详细分析

- wechatauto/db.py 中是**惰性加载**（_get_zstd_module），缺失时回退到 blob 提取
- exporters/media_archiver.py 中也是 try/except 导入，缺失时 _zstd=None
- 但微信 4.x 长文本和文件消息内容都是 zstd 压缩，缺失会导致这些消息无法正确读取
- 结论：功能必需，已正确声明

## 依赖遗漏清单

| 包名 | 问题 | 建议 |
|------|------|------|
| cryptography | 未在 requirements.txt | 应添加，建议固定当前验证版本 |
| colorama | 未在 requirements.txt | 应添加，建议固定当前验证版本 |

## 处理建议

1. requirements.txt 补充：
   - `cryptography`（wechatauto 运行必需）
   - `colorama`（wechatauto 日志必需）
2. 这两个包是 wechatauto-replica 的运行依赖，不是自研代码直接依赖
3. 由于 wechatauto/ 暂不纳入首次提交，requirements.txt 是否包含它们取决于项目分发策略：
   - 如果完整分发（含 wechatauto/）：必须包含
   - 如果只分发自研代码：应在文档中说明运行 wechatauto-replica 需要这些依赖

## 版本建议

需在干净 venv 中实测确认当前安装的版本，再固定。
