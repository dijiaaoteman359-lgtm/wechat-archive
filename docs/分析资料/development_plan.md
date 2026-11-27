# 自有微信导出助手开发计划

> 基于对 Moect 的研究，制定我们自己的开发路线。
> 原则：**复用已验证的 MIT 链路（wechatauto-replica），参考 Moect 的设计但不抄代码，
> 先补 Excel，再补媒体，最后考虑桌面壳。**

## 1. 现状盘点（2026-11-07）

**已有资产**：
- 工具目录：`D:\项目目录\`
- 核心：`wechatauto\db.py`（MIT，wechatauto-replica v1.2.9，148KB，已含完整解密/读取）
- 导出脚本：`export.py`（自研，已支持 HTML/TXT/CSV/JSON）
- 一键脚本：`一键导出.bat` / `安装依赖.bat`
- 已验证：24/24 库解密、196 会话、188 会话全量导出（299,159 条消息，99 秒）
- 已知限制：无 Excel、无图片解密、无语音转 WAV、无合并转发/引用回复

## 2. 阶段划分

### 阶段 1：MVP 补 Excel（本周，P0）

**目标**：三格式（HTML/Excel/TXT）齐全，能用 Excel 直接分析。

任务：
1. 加依赖：`pip install xlsxwriter`
2. 新建 `exporters/xlsx_exporter.py`：
   - 照抄 Moect excel_export.py 的流式设计（constant_memory、多 sheet、长文切分、write_string）
   - 列：时间/会话/发送者/发送者UID/类型/内容/消息ID/附件路径/资源说明/内容分段
3. `export.py` 加 `-f xlsx` 选项
4. CSV 改 utf-8-sig（Excel 打开中文不乱码）
5. HTML 加顶部搜索框（照 Moect HTML_JS 的实时过滤逻辑）
6. 写测试：用虚构数据造 5 万条消息，验证 xlsx 不爆内存、sheet 自动切

**验收**：
- [ ] `python export.py -f xlsx -c 杨祎航` 出 xlsx，打开正常
- [ ] 30 万条全量导出 xlsx <500MB RSS
- [ ] Excel 中文不乱码、长文截断合理
- [ ] 公式注入样本 `=1+1` 显示为文本

**预计工作量**：1 个工作日。

### 阶段 2：消息类型补强（P1）

**目标**：引用回复、合并转发、群成员昵称。

任务：
1. 在 `wechatauto/db.py` 的消息解析层加：
   - 解析 appmsg subtype=57（引用回复）→ 抽 refermsg 的 displayname/content/svrid
   - 解析 appmsg subtype=7/19/20（合并转发）→ bounded 递归（深度≤6、条数≤5000）
2. HTML 渲染：
   - 引用回复渲染成"引用块"（浅灰底、小字号）
   - 合并转发渲染成可折叠卡片，点开看子消息
3. 补 chatroom_member 表解析，群里显示发送者真实昵称（不再只显示 wxid）
4. 补"孤儿会话"扫描（扫 Msg_ 表发现 SessionTable 里没有的会话）

**验收**：
- [ ] 含引用回复的会话导出后，HTML 里引用块正常
- [ ] 合并转发能展开看 N 条子消息
- [ ] 群聊消息显示发送者昵称而非 wxid

**预计工作量**：2-3 个工作日。

### 阶段 3：媒体导出（P1，可选）

**目标**：HTML 打开能看到图片、能播放语音。

任务：
1. 加 .dat 图片解密：
   - 老版 256 种 XOR 暴力
   - V1 固定 key
   - V2 账号 AES key（需再扫一次内存，参考 Moect find_dat_aes_key）
2. 加语音：
   - 从 VoiceInfo 取 SILK blob
   - `pip install pysilk-mod` 转 WAV
3. 视频/文件：`msg/video/`、`msg/file/` 明文目录整体拷贝
4. HTML 里 `<img src="media/...">` 嵌入图片

**验收**：
- [ ] 含图片的会话导出后 HTML 里能看到图
- [ ] 语音能播放 WAV
- [ ] 图片缺失时显示占位符不报错

**预计工作量**：3-5 个工作日。

### 阶段 4：产品化（P2，可选）

**目标**：不只是脚本，是个点点点的工具。

任务：
1. pywebview 壳（参考 Moect app.py）：
   - 主窗口：左侧会话列表，右侧消息预览
   - "连接微信"按钮 → 自动取密钥解密
   - 导出任务页：进度条、取消按钮、打开文件
2. React 前端（可参考 QQ Chat Exporter 组件，但不要直接抄 GPL 代码）
   - 或先用更简单的方案：本地 HTML+JS（不需要 React）
3. 导出选项：跳过图片/视频/语音、快速模式、时间范围选择
4. ZIP/AES-256 加密归档

**预计工作量**：1-2 周。

### 阶段 5：朋友圈/表情包（P3，远期）

Moect 1.2.7 已加朋友圈九宫格、表情包分类导出。我们暂时不做。

## 3. 技术选型决策表

| 决策点 | 选择 | 理由 |
|---|---|---|
| 核心解密 | 复用 wechatauto-replica（MIT） | 已验证、免费、协议干净 |
| Excel | **xlsxwriter**（不用 openpyxl） | 流式、大文件、防注入 |
| 语音转码 | pysilk-mod | Moect 已验证 |
| 图片解密 | 自研（参考 Moect 思路） | 避免抄 GPL 代码 |
| 桌面壳 | 暂不做，命令行优先 | 用户当前接受 .bat 双击 |
| 打包 | 暂不做 PyInstaller | 用户本机有 Python |
| 演示数据 | 造虚构 SQLite | 开发期不碰真库 |

## 4. 文件规划

```
D:\项目目录\
├─ wechatauto\              # MIT 核心（不动）
│   ├─ db.py
│   ├─ logger.py
│   └─ param.py
├─ exporters\               # 新增：格式导出器
│   ├─ __init__.py
│   ├── html_exporter.py
│   ├── txt_exporter.py
│   ├── csv_exporter.py
│   ├── json_exporter.py
│   └── xlsx_exporter.py    # 阶段1新增
├─ media\                   # 阶段3新增
│   ├─ dat_decrypt.py
│   └─ silk_to_wav.py
├─ export.py                # 主编排（瘦身后只做参数解析+调度）
├─ analysis\                # 本次产出的 7 份研究文档
├─ 一键导出.bat
├─ 安装依赖.bat
├─ 使用说明.txt
├─ NOTICE.txt
└─ requirements.txt
```

## 5. 合规红线（贯穿始终）

1. **不读取/复制用户真实微信数据库以外的数据**——分析阶段用虚构测试数据
2. **不绕过 ExportWeChat 授权**——不碰它的二进制、不逆它的授权服务器
3. **不公开分发**——工具仅本机自用
4. **不复制 Moect GPL 代码**——参考设计思路，代码自研；MIT 层用 wechatauto
5. **不自动操作微信**——只读本地文件，不发消息、不点按钮
6. **不打包上传**——不做任何网络上报

## 6. 下一步

等用户指令。本轮按要求**不修改代码**，只完成研究与文档。
用户确认方向后，从"阶段 1：加 Excel 导出"开始动。
