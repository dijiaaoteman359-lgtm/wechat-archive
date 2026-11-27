# MIT 许可证添加报告

> 时间：2026-11-08

## 修改文件

| 文件 | 操作 |
|------|------|
| LICENSE | 新增（MIT License 全文，2026, [Copyright Holder]） |
| README.md | 增加许可证章节，区分 MIT 和 Apache-2.0 |

## 适用范围

- **MIT：** export.py、search.py、exporters/、analysis/ 等本项目自研代码
- **Apache-2.0：** wechatauto/ 目录（保持不变）

## 检查结果

- ✅ 根目录 LICENSE 存在，MIT 全文完整
- ✅ wechatauto/LICENSE 仍为 Apache-2.0，未被替换
- ✅ README 明确区分两种许可证
- ✅ 版权持有人使用 [Copyright Holder] 占位符
