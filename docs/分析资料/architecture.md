# Moect 技术架构分析

> 研究对象：GitHub [mofan6/Moect](https://github.com/mofan6/Moect)（v1.2.7，434 star，93 fork，GPL-3.0）
> 定位：Windows 微信 4.x 聊天记录导出、备份与离线归档桌面工具
> 分析视角：高级 Python 工程师 / 架构师；分析时间 2026-11-07

## 1. 一句话定位

Moect 是一个 **"本地解密 + 本地解析 + 本地渲染"** 的纯离线桌面应用：
Python 3.11 后端负责取密钥/解密/读库/导出，React + TypeScript 前端通过
pywebview（WebView2）展示会话与任务，全程无服务端接收聊天记录。

```
┌──────────────────────────────────────────────────────────────┐
│  Windows 10/11 x64 + WebView2 Runtime                        │
│                                                              │
│  ┌────────────── pywebview / WebView2 壳 ───────────────┐   │
│  │  frontend/  React 19 + Vite + TS + Tailwind4         │   │
│  │  (会话列表 / 消息浏览 / 导出任务 / 设置)              │   │
│  └──────────────▲─────────────────────────────────────────┘   │
│                 │ JS↔Python bridge (pywebview js_api)        │
│  ┌──────────────┴─────────────────────────────────────────┐   │
│  │  Python 后端 (PyInstaller 打包)                        │   │
│  │  app.py / edge_app.py   入口、窗口、窗口控制           │   │
│  │  core/service.py        暴露给前端的 API（连接/会话/导出）│  │
│  │  core/exporting.py      导出任务编排（后台线程/进度/取消）│  │
│  │  core/excel_export.py   XLSX 流式写出                   │  │
│  │  core/media_codec.py    语音 silk→wav、ffmpeg 转码      │  │
│  │  core/demo.py           虚构演示数据（无微信也能跑）     │  │
│  │  ─────────────────────────────────────                  │   │
│  │  wx4/  微信 4.x 专项：                                 │   │
│  │   paths.py    数据目录/账号目录探测                     │   │
│  │   key.py      从 Weixin.exe 内存提取 SQLCipher 主密钥   │   │
│  │   decrypt.py  页级 AES-CBC 解密 + WAL 合并              │   │
│  │   reader.py   解密后库 → 会话/消息/联系人 模型           │   │
│  │   media.py    .dat 图片 V1/V2/V4 解密、语音 SILK        │   │
│  │   forward.py  合并转发 bounded 递归解析                  │   │
│  │   export.py    TXT/CSV/JSON/HTML 直出                   │   │
│  └──────────────▲─────────────────────────────────────────┘   │
│                 │ 只读快照                                    │
│  ┌──────────────┴─────────────────────────────────────────┐   │
│  │  xwechat_files\<wxid>_<hex>\db_storage\*.db  (加密)    │   │
│  │  xwechat_files\<wxid>_<hex>\msg\attach\...  (.dat 图片) │  │
│  │  xwechat_files\<wxid>_<hex>\msg\video\ msg\file\ (明文) │  │
│  └─────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────┘
```

## 2. 技术栈

| 层 | 选型 | 关键依赖（requirements.txt） |
|---|---|---|
| 桌面壳 | pywebview 6.1 + WebView2（备选 PySide6 6.12） | pywebview, pythonnet, PySide6 |
| 前端 | React 19 + TypeScript + Vite 7 + Tailwind 4 + Radix UI + framer-motion | 见 frontend/package.json |
| 进程/内存 | ctypes + psutil 7.2 | psutil |
| 密码学 | pycryptodomex（AES-128-ECB/CBC、HMAC） | pycryptodomex 3.24.1 |
| 内容解压 | zstandard（微信4.x compress_content 用 zstd） | zstandard 0.25.0 |
| 语音 | pysilk-mod（SILK→PCM/WAV） | pysilk-mod 1.6.4 |
| 媒体转码 | imageio-ffmpeg（ffmpeg 二进制随包） | imageio-ffmpeg 0.6.0, Pillow 12 |
| 打包 | PyInstaller 6.22 + Inno Setup 6.5 | pyinstaller |
| Excel | xlsxwriter（**未写进 requirements.txt，疑似间接依赖或漏列**） | xlsxwriter |

## 3. 进程与线程模型

- **单窗口主线程**：pywebview 持有 WebView2，前端 UI 跑在 WebView 进程里。
- **Python 后端**：pywebview 自动开一个渲染线程跑 JS，Python 侧通过 `js_api`
  暴露方法（`core/service.py` 一类的类），前端 `window.pywebview.api.xxx()` 调用。
- **导出任务**：后台线程（`core/exporting.py`）执行，通过 `progress(callback)`
  把进度推回前端；前端传入 `cancel` 回调做取消。`decrypt_all`、`write_excel`
  里都能看到逐页/逐行 `cancel()` 检查点。
- **密钥扫描**：`key.py` 里的 `_read_checked` 在每 2MB 读块处检查 `cancel()`，
  避免长扫描卡死 UI。

## 4. 前后端通信契约（推断）

前端不直接碰 SQLite；所有数据经由 Python 暴露：
- `describe()` / `find_account()` → 环境信息、账号列表（paths.describe）
- `connect_wechat()` → KeyExtractor.extract() + decrypt_all()
- `list_sessions()` → Wx4Data.sessions()
- `get_messages(username, ...)` → Wx4Data.messages(...)
- `create_export_task(...)` → 后台调 export_all / write_excel
- 任务进度通过前端轮询或事件回调刷新

## 5. 构建与分发

```powershell
python -m venv .venv && pip install -r requirements.txt
npm ci --prefix frontend && npm run build --prefix frontend   # 产物到 static/
python build.py            # PyInstaller 打 Windows exe
.\installer\build.ps1      # Inno Setup 出一键安装包
```

- 安装包缺 WebView2 时联网自动补运行时。
- 用户数据（配置、任务、快照、媒体密钥缓存）放在 `文档\Moect\`，卸载不删。
- 自带 `updater.py` / `publisher_app.py` / `publisher_cloud.py`：
  软件内检查更新、下载、静默应用（Markdown 公告、已读记忆）。

## 6. 关键架构决策点评

| 决策 | 理由 | 对我们的启示 |
|---|---|---|
| 先**整库解密成明文快照**再读，而不是 SQLCipher 在线解密 | 微信运行时独占 .db；快照 + WAL 合并可拿到最新消息；后续 SQL 查询零加解密开销 | 我们已采用同样策略（wechatauto db.py），可继续 |
| 密钥按 **salt 索引**缓存（salt_hex → enc_key） | 一个账号里不同库 salt 可能不同，HMAC 校验命中即缓存 | 我们 keys.json 可照此结构 |
| 内存扫描按 **Config.Cipher 字符串定位对象**而非裸扫 x'..' | 4.1+ 内存里 raw key 被 XOR 掩码，找不到明文 | 与我们已验证的链路一致 |
| 图片密钥**单独再扫一次内存**（find_dat_aes_key） | .dat V2/V4 的 AES key 是账号级，与 DB key 不同 | 我们当前未做图片解密；要做缩略图/原图必须补这步 |
| 导出时**流式写 XLSX**（constant_memory + 多 sheet） | 单 sheet 上限 1048576 行，30 万条会爆；constant_memory 不把所有行驻留内存 | Excel 方案必须照抄这两点 |
| 合并转发 **bounded 递归**（深度≤6、总数≤5000） | 防止恶意/损坏 XML 把进程打挂 | 做 forward 解析时一定要加预算 |
| 自带 `demo.py` 虚构数据 | 无微信环境也能演示/开发/测试 | 我们开发阶段也应该造虚构数据，不碰真库 |

## 7. 与 WeChatMsg / QQ Chat Exporter 的血缘

README 明确致谢：
- **QQ Chat Exporter**（shuakami）：前端组件、会话管理、导出流程直接复用改造。
- **WeChatMsg**（LC044）+ **WeChatMsg-4x 适配版**（chenanhan230-del）：
  微信读取/解析/导出的基础。

也就是说 Moect = "WeChatMsg 4.x 读取层 + QQ Chat Exporter 前端皮 +
pywebview 桌面壳 + 自己补的图片/语音/Excel/打包/更新"。
我们自研时不必从零写前端，可参考这种"读取层开源 + 壳自研"的分层。
