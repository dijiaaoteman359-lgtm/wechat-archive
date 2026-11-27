# 桌面应用改造技术审查

> 日期：2026-11-08
> 审查对象：微信聊天记录导出助手 v1.1.0

## 一、现有架构分析

### 模块划分
- `export.py`：argparse 命令行入口，包含初始化 WeChatDB、列会话、加载消息、调度五种导出格式
- `search.py`：search_in_chat()、search_all_chats()、render_search_html()
- `exporters/xlsx_exporter.py`：export_xlsx()
- `exporters/media_archiver.py`：MediaArchiver 类
- `wechatauto/db.py`：WeChatDB（第三方，不修改）

### 现有调用链
```
argparse -> WeChatDB() -> list_message_chats() -> load_chat_messages()
         -> render_html/txt/csv/json/xlsx + MediaArchiver
search模式 -> search_all_chats() -> render_search_html()
```

### 可复用程度
所有核心函数都是纯 Python 函数，接收参数返回结果，不依赖 argparse 上下文。**可以直接被 GUI 调用。**

## 二、回答核心问题

### A. 后端是否适合接入 PySide6？
**适合。** 业务函数已经与 CLI 解耦，只需把 argparse 参数替换为 GUI 传入的字典即可。

### B. 哪些可复用，哪些需封装？
**直接复用：**
- export.py 中的 render_html/txt/csv/json
- exporters.xlsx_exporter.export_xlsx
- exporters.media_archiver.MediaArchiver
- search.py 全部函数
- sanitize、fmt_time 等工具函数

**需封装：**
- main() 中的导出循环（拆成独立函数，接收回调用于进度）
- WeChatDB 初始化（封装为带状态的服务类）

### C. 避免 GUI 卡死
使用 QThread 后台线程执行导出，主线程只负责 UI。每个会话导出完成后通过信号回调进度。

### D. 进度/取消/日志
- QThread + pyqtSignal 报告进度（当前会话/总数/消息数）
- 取消标志位：线程循环中检查 threading.Event
- 日志：print 重定向到 Qt 信号，显示在日志面板
- 异常：try/except 捕获后通过信号弹窗提示

### E. 界面设计
见下文。

### F. 打包和安装
- PyInstaller 打包为单目录 EXE
- Inno Setup 生成安装包，创建桌面快捷方式和开始菜单
- 配置文件存 %APPDATA%

### G. 保留命令行
export.py 的 argparse main() 保持不变，GUI 作为新入口 main_gui.py，两者共享业务函数。

### H. 测试
- 业务层：现有 6 组测试继续用
- GUI 层：用 pytest-qt 做控件测试
- 打包验收：干净 Windows 虚拟机

## 三、推荐架构

```
gui/
├── main.py              # GUI 入口
├── main_window.py       # 主窗口（QStackedWidget）
├── pages/
│   ├── home_page.py     # 首页
│   ├── export_page.py   # 导出
│   ├── search_page.py   # 搜索
│   ├── files_page.py    # 文件管理
│   └── settings_page.py # 设置
├── workers/
│   ├── export_worker.py # QThread 导出
│   └── search_worker.py # QThread 搜索
└── widgets/             # 自定义控件
```

## 四、界面布局

### 首页
- 顶部：软件状态（微信是否运行、当前账号）
- 中部：5 个功能卡片（导出/搜索/文件/设置/关于）
- 底部：最近导出记录

### 导出页
- 左侧：会话列表（QListWidget，复选框，搜索框过滤）
- 右侧：格式选择（5 个复选框）、时间范围（QDateEdit）、输出目录（QLineEdit+浏览按钮）
- 底部：导出按钮、进度条、日志输出区

### 搜索页
- 顶部：关键词输入框、会话范围下拉、时间范围
- 中部：结果列表（表格：时间/会话/发送者/内容摘要）
- 底部：搜索按钮、打开结果 HTML 按钮

### 文件管理
- 显示导出目录结构
- 双击打开文件
- "打开输出目录"按钮

### 设置
- 默认输出目录
- 日志级别
- 微信数据目录（高级）
- 关于

## 五、分阶段计划

| 阶段 | 内容 | 验收 |
|------|------|------|
| 1 | 主窗口框架 + 首页 + 设置页 | 窗口能打开，设置能保存 |
| 2 | 导出页 + QThread | 能选会话、选格式、看到进度条、导出完成 |
| 3 | 搜索页 | 能搜索、看结果、打开 HTML |
| 4 | 文件管理页 | 能浏览导出目录 |
| 5 | PyInstaller 打包 + Inno Setup | 干净 Windows 安装运行 |

## 六、第一阶段新文件

- `gui/__init__.py`
- `gui/main.py`
- `gui/main_window.py`
- `gui/pages/home_page.py`
- `gui/pages/settings_page.py`
- `gui/workers/base_worker.py`

## 七、结论

- **建议采用 PySide6**：成熟、文档全、LGPL 协议适合打包
- **保留现有后端**：不重写业务代码，GUI 只做接口调用
- **第一阶段**：搭主窗口框架和两个静态页面
- **第一阶段验收**：能双击启动 GUI，窗口正常显示，设置能保存到配置文件

## 风险

- PyInstaller 打包后 wechatauto 的 ctypes 调用可能需要额外配置
- 微信未运行时的错误提示需要友好
- EXE 体积较大（PySide6 ~100MB）
