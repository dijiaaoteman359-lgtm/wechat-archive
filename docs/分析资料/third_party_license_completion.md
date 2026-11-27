# wechatauto 许可证补充报告

> 时间：2026-11-08

## 原始许可证来源

- 从 PyPI 下载 wechatauto_replica-1.2.9.tar.gz 源码包
- 包根目录含 `LICENSE` 文件（Apache-2.0 全文）
- **无 NOTICE 文件**

## 新增文件

- `wechatauto/LICENSE` — Apache-2.0 全文，直接复制自 v1.2.9 源码包

## 本地代码与 v1.2.9 逐文件比较

| 文件 | 结果 |
|------|------|
| wechatauto/db.py | ✅ 完全一致（0 处差异） |
| wechatauto/param.py | ✅ 完全一致（0 处差异） |
| wechatauto/logger.py | ✅ 完全一致（0 处差异） |
| wechatauto/__init__.py | 未比较（本地为空，原包可能不同） |

## 结论

- 本地 wechatauto/ 三个核心文件与 v1.2.9 源码包**逐行一致**，未做任何修改
- LICENSE 已补充，Apache-2.0 义务已履行
- 无 NOTICE 文件需要保留

## 剩余风险

1. README 中应注明 wechatauto/ 来自 fanyuantaier/wechatauto-replica v1.2.9，Apache-2.0
2. 本项目自研代码（export.py、search.py、exporters/）许可证应单独声明，不要混同为 Apache-2.0
