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
  "schema": "boardgate-ir/0.2",
  "project":  { "name", "file", "format", "boards": [], "pcbs": [] },
  "source":   { "root", "index", "index_sha256", "format", "netlist"?: {"header","nets"} },
  "sheets":   [{ "uuid", "title", "schematic_uuid", "schematic_name", "board_uuid",
                 "file", "doc_types", "component_count", "netlabel_count", "wire_count" }],
  "components": [{ "id", "sheet_uuid", "ref", "value", "device_name", "device_uuid",
                  "footprint_name", "part_id", "multi_part_group", "mirrored",
                  "rotation", "x", "y", "symbol_name", "drawing", "attrs": {} }],
  "netlabels": [{ "id", "sheet_uuid", "text", "x", "y" }],
  "wires":     [{ "id", "sheet_uuid", "points": [{"x","y"}], "net" }],
  "nets":      [{ "name", "pins": [{ "ref", "pin", "part", "io" }] }],
  "netlist_only_refs": [],
  "warnings":  []
}
```

`ref` / `value` 是按候选键顺序取的第一个非空值（`Designator` → `Reference` → `@Reference` →
`Part Number`；`Value` → `@Value` → `Name`）。不同来源工程键名不一致，顺序在
`src/boardgate/model.py` 的 `REF_KEYS` / `VALUE_KEYS` 一处维护。

v0.2 相对 v0.1 的增量（都来自 W3 实测）：

- `components[].drawing`：客户端每张图页会自动带一个 `Drawing-Symbol_A4` 图框器件。它不是电路器件，
  差分与规则必须用 `electrical_components()` 过滤，否则「位号缺失」类规则会把图框误报成违规。
- `components[].symbol_name`：客户端生成的工程里 `DeviceName` / `FootprintName` 常为 `null`，
  真正的库引用在 `Device` / `Symbol` / `Footprint` 三个 uuid 属性上；可读的符号名从 `partId`（形如
  `电阻.1`）前缀得到。
- `wires[].net`：导线自己的网络名。实测它不在 `WIRE` 载荷里，而是一条 `key="NET"` 的 `ATTR`
  （`parentId` = 导线 id），客户端 `addNetLabel` 落盘就是这个形态，不存在独立的 `NETLABEL` 记录。
- `wires[].points`：客户端生成的 `WIRE` 记录**不含几何**，几何在同文件的 `LINE` 记录里，
  靠 `lineGroup` 指回 `WIRE` id；一条导线可能是多段 `LINE`，解析器按端点相接串成折线。
- `nets` / `netlist_only_refs` / `source.netlist`：由 `--netlist` 合并进来的引擎真值。

## 三条产出路径的定位

| 路径 | 是否需客户端 | 能提供什么 | 缺什么 |
|---|---|---|---|
| 文本解析 `boardgate parse <工程目录>` | 否，纯离线 | 器件、位号、值、封装、图页、网络标签、导线几何与线名 | **真实连通性**（net → pin 列表） |
| 文本 + 网表 `boardgate parse <目录> --netlist <文件>` | 否（网表由引擎侧产出后入库） | 上面全部 + `nets` 真值 | 需要有人先跑一次引擎导出 |
| 全引擎路径 | 是 | 网表、BOM、DRC 一次拿全 | GitHub runner 跑不了，只适合本地/自助机 |

所以纯文本路径下 `nets` 恒为空数组，门禁规则必须按「连通性未知」降级：涉及网络连接的规则
（例如关键网络白名单）标记为 `skipped`，而不是默认通过——宁可少判，不可误判。

`merge_netlist()` 会在合并时做双向交叉校验：网表里有、原理图文本侧找不到的位号进
`netlist_only_refs` 并写入 `warnings`；反向缺失也写一条 warning。这两条是「网表与工程不是同一版」
的第一道探针。

## 已知未覆盖（W2 边界）

1. 多部件器件（一个符号多个 PART）：`part_id` 已保留，但「同一位号的各部件归并」尚未实现。
2. PCB 侧：只统计 `profile.pcbs`，`.epcb2` 的图层 / 走线 / 焊盘尚未进 IR（差分主要盯原理图与 BOM）。
3. `.eprj2`：文本路径不支持（二进制单库），只能走引擎路径。
