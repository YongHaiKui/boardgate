# W6 · 整板体检与 BOM 层

日期：2026-12-08
目标：补齐 W5 遗留的两项——整板体检入口、BOM 判定（含真实导出格式），并保持「不装客户端也能跑」。

## 交付

| 文件 | 内容 |
|---|---|
| `src/boardgate/audit.py` | 整板体检规则 A001–A005、`audit_snapshot()`、`audit_to_dict()` |
| `src/boardgate/parse/bom.py` | BOM 读取：UTF-16LE/UTF-8/BOM 前缀识别、tab/逗号分隔、位号索引 |
| `src/boardgate/bomdiff.py` | 两版 BOM 差分（4 类事件）+ `compare_bom()` |
| `src/boardgate/rules.py` | `RuleContext.bom_diff`、规则 **R009**（BOM 必须跟着工程改） |
| `src/boardgate/cli.py` | 新增 `audit`、`bom` 子命令；`gate` 加 `--bom-old/--bom-new` |
| `tools/make_bom_fixture.py` | 从真实 BOM 派生 v2 夹具（删 C2、R3 组 1k→2.2k、加 C24） |
| `tests/test_bom.py` | 11 条：真实文件结构、位号查表、两版差分、R009 接线、无 BOM 不触发 |
| `docs/rules-v0.md` | 补 R009 行、整板体检表、BOM 层说明 |
| `README.md` | `audit` 与 `bom` 两个新可运行示例 + 状态推进到 W6 |
| `.github/workflows/boardgate.yml` | selftest 增加 audit 与 bom 两步 |

## 真实 BOM 格式（实测）

在临时副本上无头打开 `samples/legacy/EIS Board.eprj2`，`getBomFile('eis_bom','csv')` 返回 5,428 B：

- **UTF-16LE，开头 `FF FE`**，行尾 CRLF；
- **制表符分隔**，表头 10 列：`No. Quantity Comment Designator Footprint Value Manufacturer Part Manufacturer Supplier Part Supplier`；
- 一行一个料号分组，`Designator` 是逗号分隔的位号列表，`Quantity` 与位号个数一致（29 行料号 / 位号合计 84）；
- **没有单价列** → 不做金额估算，只做结构比对（此前 README 里写的「BOM 成本 12.40 → 14.20 元」示例已作废）。

踩到两个坑：

1. 首次调用省略 `fileType`，在 w3 夹具上抛 `TypeError: Cannot read properties of undefined (reading 'uuid')`——w3 工程的 `Board1.schematic` 为 `null`，没有绑定原理图；有 PCB 的真实工程才导得出 BOM。记 **C19**：`getBomFile` 需要工程已绑定板级，且建议显式传 `fileType`。
2. JS 侧用 `TextDecoder('utf-8')` 读 UTF-16 字节，得到 NUL 交错乱码（`N\x00o\x00.\x00`）；落盘夹具时按 `text.replace('\x00','')` 还原成真实文本再以 UTF-16LE 重写。记 **C20**：读 BOM 字节必须按 BOM 前缀选解码器，不要假设 UTF-8。

## 两个入口的分工（写进规则文档）

`gate` 判变更，`audit` 判当前绝对状态。同一块 w3 夹具：`gate` 说「删 C1 阻断」，`audit` 说「3V3 无去耦电容警告」——前者是这次改动的问题，后者是这块板子一直存在的问题。因此 `audit` 默认只报告（`--fail-on` 才拦），避免老工程的历史问题把门禁永远置红。

## BOM 判据

按**位号**展开（位号是业务主键，C17）：位号在新版消失 → `bom_part_removed`(warn)；`Comment/Value/Footprint` 变化 → `bom_spec_changed`(warn)；新位号 → `bom_part_added`(info)；同料号位号组大小变化 → `bom_group_size_changed`(info)。实测 v1→v2：1 少料 + 1 新增 + 3 规格变更（R3/R17/R18）。

## 测试

```
python -m unittest discover -s tests
Ran 62 tests in 0.32s
OK
```

新增 11 条：真实文件 29 行 / 位号合计 84 / 表头列位；`idx['R2'].value == '10k'`、`idx['U8'].comment == 'AD5933_AD5933'`；UTF-8 tab 变体；缺 `Designator` 列报错；删行/改规格/加行三类差分；同版自比空集；R009 接线（warn/info）与无 BOM 不触发。

## 遗留

- PR 真发评论仍未做（workflow 只写 `$GITHUB_STEP_SUMMARY` + artifact）。
- 演示视频未做。
- `audit` 尚未覆盖 PCB 侧（叠层、线宽、间距）——离线文本路径能读到 `.epcb2`，但判定口径还没定，留给 W7。
- BOM 无单价，成本类规则需用户自备价格表（未做）。
