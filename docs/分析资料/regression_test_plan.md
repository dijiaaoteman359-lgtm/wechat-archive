# 回归测试规范

> 版本：v1.1.0
> 日期：2026-11-08

## 一、现有测试审查

| 文件 | 覆盖功能 | 数据 | 独立运行 |
|------|---------|------|---------|
| _test_file_archive.py | 文件归档、重名、复制失败、路径安全 | 虚构+临时目录 | ✅ |
| _test_media.py | 视频归档、缩略图、packed_info 解析 | 虚构+临时目录 | ✅ |
| _test_search.py | 搜索匹配、时间过滤、类型过滤、分页、HTML 转义 | 虚构 | ✅ |
| _test_xlsx.py | XLSX 多 Sheet、超长文本、公式安全、流式写入 | 虚构 | ✅ |

**特点：** 全部使用虚构数据和临时目录，不连接真实微信数据库，不修改真实文件。

**缺失覆盖：**
- HTML/TXT/CSV/JSON 导出格式无独立测试
- 跨会话搜索（search_all_chats）无测试
- 上下文查看（get_context）未接入 CLI，无测试
- 异常消息隔离（单条失败不中断）无测试

## 二、测试分层

### 第一层：单元测试（每次改代码必跑）
- 虚构数据，不连真实数据库
- 现有：_test_search.py、_test_xlsx.py、_test_file_archive.py、_test_media.py
- 运行：`python _test_search.py && python _test_xlsx.py && python _test_file_archive.py && python _test_media.py`

### 第二层：集成测试（改导出/归档模块时跑）
- 验证模块间协作
- 目前无独立集成测试，建议后续补充

### 第三层：真实环境验收（发版前跑）
- 使用真实微信环境
- **只读操作：** 导出、搜索
- **写操作：** 只写导出结果目录，不修改微信原始数据
- 禁止：修改微信数据库、删除原始附件、上传数据

## 三、回归测试清单

| 测试项 | 方式 | 现有测试 | 已覆盖 | 频率 |
|--------|------|---------|--------|------|
| XLSX 多 Sheet | 单元 | _test_xlsx.py | ✅ | 每次 |
| XLSX 超长文本 | 单元 | _test_xlsx.py | ✅ | 每次 |
| XLSX 公式安全 | 单元 | _test_xlsx.py | ✅ | 每次 |
| XLSX 大数据量 | 单元 | _test_xlsx.py (10k/100k) | ✅ | 发版前 |
| 文件归档正常 | 单元 | _test_file_archive.py | ✅ | 每次 |
| 文件重名/覆盖 | 单元 | _test_file_archive.py | ✅ | 每次 |
| 路径安全 | 单元 | _test_file_archive.py | ✅ | 每次 |
| 视频归档 | 单元 | _test_media.py | ✅ | 每次 |
| packed_info 解析 | 单元 | _test_media.py | ✅ | 每次 |
| 中文搜索 | 单元 | _test_search.py | ✅ | 每次 |
| 大小写不敏感 | 单元 | _test_search.py | ✅ | 每次 |
| 空关键词 | 单元 | _test_search.py | ✅ | 每次 |
| 特殊字符 | 单元 | _test_search.py | ✅ | 每次 |
| 时间过滤 | 单元 | _test_search.py | ✅ | 每次 |
| 类型过滤 | 单元 | _test_search.py | ✅ | 每次 |
| HTML 转义 | 单元 | _test_search.py | ✅ | 每次 |
| 分页边界 | 单元 | _test_search.py | ✅ | 每次 |
| HTML/TXT/CSV/JSON 导出 | — | 无 | ❌ | 发版前人工 |
| 跨会话搜索 | — | 无 | ❌ | 发版前真实环境 |
| 异常消息隔离 | — | 无 | ❌ | 建议补充 |
| HTML 媒体相对路径 | — | 无 | ❌ | 发版前人工 |

## 四、日常回归流程

1. **改代码前：** 确认当前测试全部通过
2. **改代码后：** 先跑四个 _test_*.py，全部通过再继续
3. **修改 exporters/ 或媒体归档：** 必须重跑 _test_file_archive.py 和 _test_media.py
4. **修改 search.py：** 必须重跑 _test_search.py
5. **修改 export.py CLI：** 人工验证 `--help` 输出
6. **发版前：** 真实环境跑一次完整导出 + 跨会话搜索

**测试失败判断：**
- 先确认是否修改了接口签名
- 虚构测试失败 = 新缺陷，修复后再继续
- 真实环境失败 = 先确认是否微信版本变化或附件被清理

**避免误操作真实数据：**
- 单元测试全部用 tempfile，不碰真实路径
- 真实环境验收只写导出结果目录
- 不修改 wechatauto/ 目录

## 五、结论

**当前测试体系基本可支撑 v1.1.0 日常维护。**

最值得补充的三个测试缺口：
1. **跨会话搜索（search_all_chats）单元测试** — 目前只测了单会话
2. **异常消息隔离测试** — 单条消息损坏不应中断整个会话
3. **HTML 导出基本结构测试** — 验证 HTML 文件生成和媒体相对路径
