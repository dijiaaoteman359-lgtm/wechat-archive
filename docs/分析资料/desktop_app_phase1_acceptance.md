# 桌面应用第一阶段验收报告

## 一、阶段目标

搭建 PySide6 桌面应用主窗口框架，实现首页与设置页面，不接入真实微信数据库，不修改现有业务代码。

## 二、新建文件

| 文件 | 职责 |
|------|------|
| `gui/__init__.py` | GUI 包初始化 |
| `gui/main.py` | 程序入口，创建 QApplication 与 MainWindow |
| `gui/main_window.py` | 主窗口，左侧深色导航 + 右侧 QStackedWidget，管理 6 个页面切换 |
| `gui/pages/__init__.py` | 页面子包初始化 |
| `gui/pages/home_page.py` | 首页，展示软件名称、版本 v1.1、简介、3 个功能卡片入口 |
| `gui/pages/settings_page.py` | 设置页，QSettings 持久化导出目录，浏览按钮调用系统文件夹选择对话框 |
| `gui/pages/placeholder_page.py` | 通用开发中占位页，用于导出/搜索/文件管理/关于 |
| `_test_gui.py` | 4 项 GUI 自动化测试（offscreen 模式） |

## 三、技术版本

- PySide6：6.12.0
- Python：3.13.16（沙盒运行时）
- 运行平台：Windows 11（本地）

## 四、测试项目与结果

| 测试项 | 结果 |
|--------|------|
| 主窗口可以正常创建 | 通过 |
| 首页能够显示 | 通过 |
| 导航可以切换页面 | 通过 |
| 设置页面可以打开 | 通过 |
| 修改导出目录后能够保存 | 通过 |
| 重新创建窗口后能够读取之前保存的目录 | 通过 |
| 用户取消文件夹选择时不清空原有设置 | 未自动化测试（需模拟对话框取消），代码逻辑为 `if d:` 守卫，取消时 d 为空字符串，不会写入编辑框 |

测试运行命令：
```
set QT_QPA_PLATFORM=offscreen
set GUI_TEST_MODE=1
python _test_gui.py
```

输出：
```
OK 1 主窗口创建
OK 2 首页显示
OK 3 导航切换
OK 4 设置持久化

全部 GUI 测试通过
```

## 五、修复的问题

- **测试挂起问题**：原 `_save()` 方法在 offscreen 模式下调用 `QMessageBox.information()`，会阻塞事件循环导致测试进程永不退出。已加入 `GUI_TEST_MODE` 环境变量判断，测试时不弹窗，并在保存后立即 `sync()`。

## 六、已知问题

1. 实际窗口启动（`python -m gui.main`）未在本次会话中手动目视验证，仅通过 offscreen 模式测试验证组件可创建。
2. PySide6 尚未写入 `requirements-dev.txt`。
3. 现有 6 组业务测试在安装 PySide6 后未做回归验证（理论上不影响，因为 GUI 是独立子包）。

## 七、尚未完成的功能

- 聊天导出页面（接入现有 export.py）
- 聊天搜索页面（接入 search.py）
- 文件管理页面
- 关于页面实际内容
- 窗口图标、菜单、状态栏
- 打包为 exe

## 八、安全与边界确认

- 未修改 export.py、search.py、exporters/ 任何文件
- 未修改 wechatauto/ 第三方组件
- 未执行 git commit / push
- QSettings 配置写入系统用户注册表区域（`HKEY_CURRENT_USER\Software\WeChatExportTool\WeChatExport`），不写入项目源码目录
- 未读取、复制或提交真实聊天记录
