# IR v0：规范化中间表示

IR 是 BoardGate 三层结构里「解析」层的输出、差分引擎的输入。它只描述**设计意图**，不描述排版。

## 为什么不是直接 diff `.eprj3`

`.eprj3` 是「一行一条 JSON 记录、id 随机、坐标密集」的文本格式。同一块板子重新保存一次，图元 id、
ticket、坐标都可能变，`git diff` 出来是几万行噪声。IR 的作用是把「器件 / 网络 / 物料」抽出来，
用**稳定键**对齐，让差分只关心真正改了什么。

稳定键的规则来自 W1 实测：

| 对象 | 键 | 说明 |
|---|---|---|
| 工程 | 索引文件 `<name>.eprj3` | 内含 profile（boards / schematics / sheets / pcbs），全部以 uuid 索引 |
| 图页 | `sheets[].uuid` | **不能用页名**：实测存在同一工程内两张同名 `P1`、uuid 不同 |
| 器件 | `component.key = <sheet_uuid>/<component_id>` | 图元 id 在页内唯一，跨页需拼接 |
| 网络 | `net.name` | 网络名本身是设计师给的语义 id，改名即视为变更 |

## 字段

```jsonc
{
  "schema": "boardgate-ir/0.1",
  "project":  { "name", "file", "format", "boards": [], "pcbs": [] },
  "source":   { "root", "index", "index_sha256", "format" },
  "sheets":   [{ "uuid", "title", "schematic_uuid", "schematic_name", "board_uuid",
                 "file", "doc_types", "component_count", "netlabel_count", "wire_count" }],
  "components": [{ "id", "sheet_uuid", "ref", "value", "device_name", "device_uuid",
                  "footprint_name", "part_id", "multi_part_group", "mirrored",
                  "rotation", "x", "y", "attrs": {} }],
  "netlabels": [{ "id", "sheet_uuid", "text", "x", "y" }],
  "wires":     [{ "id", "sheet_uuid", "points": [{"x","y"}] }],
  "nets":      [],          // 仅引擎路径有内容，见下
  "warnings":  []
}
```

`ref` / `value` 是按候选键顺序取的第一个非空值（`Reference` → `Designator` → `@Reference` →
`Part Number`；`Value` → `@Value` → `Name`）。不同来源工程键名不一致，顺序在
`src/boardgate/model.py` 的 `REF_KEYS` / `VALUE_KEYS` 一处维护。

## 两条产出路径，字段必须一致

| 路径 | 是否需客户端 | 能提供什么 | 缺什么 |
|---|---|---|---|
| 文本解析 `boardgate parse <工程目录>` | 否，纯离线 | 器件、位号、值、封装、图页、网络标签、导线几何 | **真实连通性**（net → pin 列表） |
| 引擎导出（W3 接入） | 是 | 网表（Protel2 / JLCEDA_PRO）给出的 net→pin 映射、BOM、DRC | 需要桌面客户端，GitHub runner 跑不了 |

所以 `nets` 在文本路径下**恒为空数组**，并在 `warnings` 里明确写一条「连通性未解析」的提示。
门禁规则必须按「连通性未知」降级：涉及网络连接的规则（例如关键网络白名单）在纯离线模式下标记为
`skipped`，而不是默认通过——宁可少判，不可误判。

## 已知未覆盖（W2 边界）

1. 多部件器件（一个符号多个 PART）：`part_id` 已保留，但「同一位号的各部件归并」尚未实现。
2. PCB 侧：只统计 `profile.pcbs`，`.epcb2` 的图层 / 走线 / 焊盘尚未进 IR（差分主要盯原理图与 BOM）。
3. `.eprj2`：文本路径不支持（二进制单库），只能走引擎路径。
