# wechatauto 第三方依赖许可证审查

> 时间：2026-11-08

## 来源确认

- **包名：** wechatauto-replica
- **PyPI 页面：** https://pypi.org/project/wechatauto-replica/
- **作者：** fanyuantaier
- **邮箱：** fanyuantaier@163.com
- **版本：** 本地使用 v1.2.9（PyPI 最新为 2.2.0.1）
- **本地文件：** wechatauto/ 目录（db.py、param.py、logger.py、__init__.py）

## 许可证

PyPI 页面明确标注：**Apache-2.0**

```
## License
Apache-2.0
```

## 本地代码修改

本地 wechatauto/db.py 头部注释为中文（"wechatauto 数据库读取模块（微信 4.x）"），与 PyPI 原版一致。本项目未修改 db.py（红线约束），仅调用其公开接口。

## 结论

| 问题 | 答案 |
|------|------|
| 来源是否确认？ | ✅ 确认（PyPI: wechatauto-replica） |
| v1.2.9 许可证是否确认？ | ✅ Apache-2.0（PyPI 页面标注） |
| 本地代码是否有修改？ | ❌ 未修改（仅调用公开接口） |
| 是否具备公开分发的许可证依据？ | ✅ Apache-2.0 允许分发和修改 |

## 待人工核实

1. Apache-2.0 要求保留原始版权声明。本地 wechatauto/ 目录**没有 LICENSE 文件**，公开前需补充 Apache-2.0 全文和原作者版权声明。
2. 原项目 GitHub 地址未在本地代码中找到，建议在 README 中注明出处和版本。
3. wechatauto 包含微信进程内存扫描和密钥提取机制，虽然 Apache-2.0 允许分发，但需在 README 中明确免责声明。
