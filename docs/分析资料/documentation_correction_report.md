# 文档修正报告

> 时间：2026-11-08

## 修改内容

### NOTICE.txt
- wechatauto 许可证：MIT → Apache-2.0
- 补充版本号 v1.2.9 和作者 fanyuantaier
- 删除"仅做必要的本地化裁剪"（实际逐文件一致，无修改）
- 补充自研代码文件范围（export.py、search.py、exporters/）

### 使用说明.txt
- 真实联系人名 → 示例联系人、示例群聊
- 补充 XLSX 格式
- 补充 v1.1 搜索功能和 --search 参数
- 目录结构中 wechatauto 许可证更正为 Apache-2.0

## 检查结果

- ✅ 无许可证表述冲突
- ✅ 无真实联系人名或群聊名残留
- ✅ 命令参数与 export.py argparse 一致（-c/-f/-s/-e/--limit/-o/-l/--search）
- ⚠️ 仍有 `D:\备份\聊天记录` 示例路径——通用示例，非真实路径

## 未解决

- LICENSE 中 [Copyright Holder] 仍为占位符，待作者确认
