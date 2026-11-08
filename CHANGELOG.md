# 更新日志

## v1.1 (2026-11-08)

### 新增
- 跨会话关键词搜索（`--search`）
- 单会话搜索（配合 `-c`）
- 时间范围过滤（`-s` `-e`）
- HTML 搜索结果页，关键词高亮
- 实测：199 会话 30 万条消息全量搜索 41.5 秒

### 修复
- media_map 中 src=None 导致路径拼接崩溃
- search.py 单条消息 content 为非字符串类型（dict/None/bytes 等）时崩溃，增加类型检查跳过异常消息

### 依赖管理与验收
- 固定运行时依赖版本：xlsxwriter==3.3.0、zstandard==0.25.0、cryptography==50.0.2、colorama==0.4.6
- 新增 requirements-dev.txt，包含测试依赖 openpyxl==3.1.5
- 安装依赖.bat 增加 Python/pip 检查和错误提示
- 全新 venv 中验证：4 个运行时依赖实际下载安装成功，export.py --help 正常
- 六组自动化测试全部通过（虚构数据，不连接真实数据库）：
  - search：17 项
  - xlsx：全部通过
  - file_archive：15 项
  - media：全部通过
  - html：17 项
  - text_csv_json：18 项
- 验证环境：Windows 11、Python 3.13.16

### 未验证项
- 干净 Windows 系统（非 venv）下的实际安装
- Python 缺失、pip 缺失、安装失败等异常分支
- 低于 3.13 的 Python 版本兼容性

## v1.0 (2026-11)

### 核心功能
- HTML / TXT / CSV / JSON / XLSX 五种格式导出
- 视频 MP4 自动归档（从 packed_info 提取本地 md5）
- 普通文件附件归档（从 XML title + totallen 匹配）
- 缩略图自动复制
- HTML 相对路径引用媒体
- 大数据量支持（实测 30 万条消息无崩溃）
