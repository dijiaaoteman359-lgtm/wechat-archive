# 打包目录

`WeChatExportTool.spec` 已按工程根目录计算路径，依赖以下资源：

- 工程根 `README.md`、`LICENSE`
- `docs/使用说明.txt`
- `assets/app.ico`、`assets/app.png`、`assets/chevron_down.png`
- `wechatauto/LICENSE`
- `packaging/version_info_v1.3.1.txt`

在工程根目录执行：

```powershell
.venv-build\Scripts\pyinstaller.exe -y --clean packaging\WeChatExportTool.spec
```

产物输出到工程根 `dist\微信聊天记录管理助手\`。
