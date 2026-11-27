# 功能差距与 Excel 方案评估

> 对比基准：我们自研工具（`D:\项目目录\`，基于 wechatauto-replica v1.2.9）
> 目标：做一个真正属于自己的、支持 HTML/Excel/TXT 三格式的 Windows 微信 4.x 导出助手。

## 1. 功能差距矩阵

| 模块 | 优先级 | Moect 有 | 我们现状 | 差距描述 | 建议 |
|---|---|---|---|---|---|
| **核心：取密钥/解密** | P0 | ✅ | ✅ | 持平（同一套 SQLCipher 4 链路） | 保持，补 passphrase 回退 |
| **HTML 导出** | P0 | ✅ | ✅ | 缺顶部搜索框、时间切换、懒加载、主题 | 给现有 HTML 加搜索框 |
| **TXT 导出** | P0 | ✅ | ✅ | 持平 | 保持 |
| **Excel 导出** | P0 | ✅ | ❌ | **完全没有** | 见第 2 节方案 |
| **CSV 导出** | P1 | ✅ | ✅ | 我们输出 utf-8 无 BOM，Excel 打开中文乱码 | 改 utf-8-sig |
| **JSON 导出** | P1 | ✅ | ✅ | 持平 | 保持 |
| **图片解密** | P1 | ✅ | ❌ | .dat 未解，HTML 里只显示 [图片] | 按第 3 节补 |
| **语音转 WAV** | P1 | ✅ | ❌ | SILK 未转 | pysilk-mod |
| **视频/文件拷贝** | P2 | ✅ | ❌ | msg/video、msg/file 明文未拷 | shutil 拷贝 |
| **引用回复渲染** | P1 | ✅ | ❌ | XML refermsg 未解析 | 解析 appmsg subtype=57 |
| **合并转发** | P1 | ✅ | ❌ | recordinfo 未解析 | bounded 递归（深度6/5000） |
| **群成员昵称** | P1 | ✅ | ✅ | Name2Id 已能用，缺 chatroom_member | 补 chatroom_member 表 |
| **孤儿会话** | P2 | ✅ | ❌ | 只信 SessionTable | 扫 Msg_ 表补全 |
| **时间范围筛选** | P0 | ✅ | ✅ | 命令行已有，UI 可后补 | 保持 |
| **批量会话导出** | P0 | ✅ | ✅ | 已做（188会话/99秒） | 保持 |
| **进度/取消** | P1 | ✅ | 部分 | 命令行 print，无取消按钮 | 后台线程 + cancel 检查点 |
| **ZIP/AES 归档** | P3 | ✅ | ❌ | 无 | 可选 |
| **演示数据** | P2 | ✅ | ❌ | 无 | 开发期造虚构数据 |
| **自更新** | P3 | ✅ | ❌ | 无 | 个人工具不需要 |

## 2. Excel (XLSX) 导出技术方案

Moect 已经趟过路，我们直接抄它的设计要点。

### 2.1 选型：xlsxwriter（不用 openpyxl）

| 维度 | openpyxl | xlsxwriter |
|---|---|---|
| 流式写 | 差（默认全内存） | **constant_memory 原生支持** |
| 速度 | 慢 | 快 2-5 倍 |
| 大文件（>4GB） | 不支持 | **use_zip64() 支持** |
| 公式注入防护 | 手动 | 内置 `strings_to_formulas=False` |
| 写已有文件 | 支持 | 不支持（我们只需新建） |

我们场景是"一次性导出大量新行"，xlsxwriter 是对的。

### 2.2 列设计（与 Moect 对齐）

| 列 | 字段 | 说明 |
|---|---|---|
| A | 时间 | `YYYY-MM-DD HH:MM:SS` |
| B | 会话 | 显示名 |
| C | 发送者 | 昵称/备注 |
| D | 发送者 UID | wxid（自己发的留空或填 me） |
| E | 消息类型 | 文本/图片/语音/视频/... |
| F | 内容 | 正文（长文切多段） |
| G | 消息 ID | server_id（字符串，防 JS 精度） |
| H | 附件路径 | 相对路径，无附件留空 |
| I | 资源说明 | 缺图/缺语音原因 |
| J | 内容分段 | `1/3` 长文切分号 |

### 2.3 关键实现要点

```python
import xlsxwriter

workbook = xlsxwriter.Workbook(path, {
    'constant_memory': True,           # 流式，不驻留行
    'tmpdir': str(Path(path).parent),  # 临时文件放输出目录
    'strings_to_formulas': False,      # 防 =cmd 注入
    'strings_to_urls': False,
})
workbook.use_zip64()                   # >4GB

HEADING = workbook.add_format({'bold': True, 'bg_color': '#ECE6FA', 'text_wrap': True})
CELL    = workbook.add_format({'text_wrap': True, 'valign': 'top', 'num_format': '@'})

EXCEL_ROWS = 1_048_576                 # 单 sheet 上限
LIMIT = 32_700                          # 单 cell 字符上限

sheet = workbook.add_worksheet('聊天记录_1')
sheet.freeze_panes(1, 0)
sheet.autofilter(0, 0, 0, 9)
sheet.set_column(0, 0, 22)
sheet.set_column(1, 4, 23)
sheet.set_column(5, 5, 80)
sheet.set_column(6, 8, 38)
sheet.set_column(9, 9, 12)
sheet.write_row(0, 0, ['时间','会话','发送者','发送者UID','消息类型',
                        '内容','消息ID','附件路径','资源说明','内容分段'], HEADING)

row = 1
for msg in messages:                   # messages 是生成器，不一次性 list
    text = msg['text']
    parts = split_long_text(text, LIMIT)   # 按字符宽度切，CJK 算 2
    for i, part in enumerate(parts, 1):
        if row >= EXCEL_ROWS:
            sheet.autofilter(0, 0, row-1, 9)
            sheet = workbook.add_worksheet(f'聊天记录_{row // EXCEL_ROWS + 1}')
            row = 1
        values = [msg['time_str'], chat_name, msg['sender'], msg['sender_wxid'],
                  msg['type_name'], part, str(msg['server_id']),
                  attachments, msg.get('resource_notice',''), f'{i}/{len(parts)}']
        for col, v in enumerate(values):
            sheet.write_string(row, col, str(v)[:LIMIT], CELL)
        row += 1
    if row % 200 == 0:
        progress(row)
workbook.close()
```

### 2.4 内存保护

- 30 万条消息 × 平均 200 字节 ≈ 60MB，本身不大；但要避免在 Python 侧 `list(all)` 再喂给 Excel
- 改造 `load_chat_messages` 为**生成器**，SQL 用 `LIMIT/OFFSET` 或 keyset 分页
- 我们当前是 `fetchall()` 全量读，对 7 万条会话已 OK（25 秒），但更大的会話应该流式

### 2.5 公式注入防护

用户正文里如果出现 `=HYPERLINK(...)`、`=cmd|...`，Excel 打开会执行。
Moect 的做法是**全部 `write_string` + 关闭自动转换**，我们照做。

### 2.6 验收标准

- [ ] 单会话 30 万条消息导出 xlsx 不爆内存（<500MB RSS）
- [ ] 单 sheet 满 1048576 行自动切 `聊天记录_2`
- [ ] 32700+ 字符长文切多段，J 列标 `n/N`
- [ ] Excel 打开中文不乱码（xlsxwriter 默认 utf-8，无 BOM 问题）
- [ ] 表头冻结、自动筛选、列宽合理
- [ ] 公式注入样本 `=1+1` 显示为字符串，不计算

## 3. 图片解密补强方案（P1，可选）

如果只做文本/表格，不做图片，可以不做。但要做到 Moect 那种"HTML 打开就能看图"，需要：

1. 从 Weixin.exe 内存扫账号级 .dat AES key（参考 media.py:find_dat_aes_key）
2. 实现三代 .dat 解码：
   - 老版 256 种 XOR 暴力
   - V1 固定 key
   - V2 AES-ECB 前缀 + XOR 尾
3. 按消息里的 md5 去 `msg/attach/<md5(username)>/` 找 `.dat`
4. 解出后写 `image/<会话>/<时间>_<md5>.jpg`
5. HTML 里 `<img src="relative/path">`

工作量：约 400 行 Python，需要再扫一次内存（限时 30s）。

## 4. 语音转 WAV（P1，可选）

```python
# pip install pysilk-mod
from pysilk import decode_file   # 或类似 API
# SILK blob → PCM/WAV
```

Moect 用 `pysilk-mod==1.6.4`。我们导出语音时先存 .silk，再在本机转 .wav。

## 5. 我们的最小可行版本（MVP）范围

**第一阶段（本周可做）**：
- [x] 核心解密/读取（已完成）
- [x] HTML / TXT / CSV / JSON 导出（已完成）
- [ ] **加 Excel 导出**（xlsxwriter，照第 2 节）
- [ ] CSV 改 utf-8-sig
- [ ] HTML 加搜索框
- [ ] 重名会话自动加后缀（已做）

**第二阶段（后续）**：
- [ ] 图片 .dat 解密
- [ ] 语音 SILK→WAV
- [ ] 引用回复、合并转发解析
- [ ] 群成员昵称补全

**第三阶段（产品化，可选）**：
- [ ] pywebview 壳 + React 前端
- [ ] 进度条/取消按钮
- [ ] ZIP/AES 归档
