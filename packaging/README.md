# 打包目录

`WeChatExportTool.spec` 已按工程根目录计算路径，依赖以下资源：

- 工程根 `README.md`、`LICENSE`
- `docs/使用说明.txt`
- `assets/app.ico`、`assets/app.png`、`assets/chevron_down.png`
- `docs/NOTICE.txt`（打包为 `wechatauto/NOTICE.txt`，第三方依赖说明）
- `packaging/version_info_v1.3.2.txt`

在工程根目录执行：

```powershell
.venv-build\Scripts\pyinstaller.exe -y --clean packaging\WeChatExportTool.spec
```

产物输出到工程根 `dist\微信档案\`。
