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
  "schema": "boardgate-ir/0.4",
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
  "pcb":      { "source", "copper_layers", "strategy", "tracks", "nets_with_tracks",
                "min_width_mil", "items": [] },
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

## PCB 视图（v0.3）

`.epcb2` 和 `.esch2` 同构：同样的「一行一条记录」流，`||` 前面是索引（`{"type","ticket","id"}`），
后面是载荷。差别是它的 id 是**复合数组**而非随机串，例如 `id = ["LAYER", 1]`、`id = ["NET", 3]`。

```jsonc
"pcb": {
  "source": "pcb\\PCB1.epcb2",
  "copper_layers": 2,
  "strategy": {},
  "tracks": 3,
  "nets_with_tracks": ["3V3", "A", "GND"],
  "min_width_mil": 6.0,
  "pads": 2,
  "vias": 1,
  "pours": 1,
  "min_via_ring_mil": 5.0,
  "items": [{ "id", "net", "layer_id", "layer_type", "start": [x,y], "end": [x,y],
              "width_mil", "locked" }],
  "pad_items": [{ "id", "net", "layer_id", "number", "x", "y", "angle",
                  "shape": { "type", "width_mil", "height_mil" },
                  "hole": { "type", "diameter_mil" } | null, "plated", "pad_type" }],
  "via_items": [{ "id", "net", "x", "y", "hole_mil", "diameter_mil", "ring_mil",
                  "via_type", "rule_name" }],
  "pour_items": [{ "id", "net", "layer_id", "name", "order", "fill_method",
                   "keep_island", "path" }]
}
```

四条实测结论（W7）：

1. **走线的网络名就在 `LINE` 载荷里**（字段 `netName`），不需要像原理图那样回指 `NET` 记录。
   这是 PCB 侧比原理图侧好解析的地方。
2. **`width` 单位是 mil**，不是 mm、也不是内部 nm。夹具里 6 / 10 / 20 就是 6mil / 10mil / 20mil。
3. **铜层判定不能只看类型名**。实测 `LAYER` 记录把 1–361 全部列出来，`15–46` 是一整段
   `SIGNAL` 层（`SIGNAL1`…`SIGNAL32`），只有 `use = true` 的那几层才是真开着的铜。
   判定规则：`layerType ∈ {TOP, BOTTOM, INNER*, SIGNAL*}` **且** `use = true`。
   初版只认 `TOP/BOTTOM/INNER` 会把 `SIGNAL` 漏掉，已改。
4. **走线的身份用几何**：`geometry_key = (net, layer, start, end)`。客户端的 `modify`
   改线宽时图元 id 不变，但「删掉重画一条」时 id 会变而几何不变；用几何做键才能把这两种情况
   分别识别成「改线宽」与「新增/删除」。

## PCB 图元视图（v0.4）

焊盘 / 过孔 / 覆铜比走线多一层「形状」：载荷字段是嵌套对象，不是扁平标量。

```jsonc
{"type":"PAD","id":"b4896e73050228c5"}||{"netName":"GND","layerId":12,"num":"2","centerX":5000,"centerY":3000,
  "padAngle":0,"hole":{"holeType":"ROUND","width":35,"height":35,"cornerRadius":11.811},
  "defaultPad":{"padType":"ELLIPSE","width":80,"height":80},"plated":true,"padType":"NORMAL", ...}

{"type":"VIA","id":"3970e9a84f55622c"}||{"netName":"GND","centerX":4000,"centerY":3600,
  "holeDiameter":20,"viaDiameter":40,"viaType":"NORMAL","ruleName":"", ...}

{"type":"POUR","id":"c3772432a432179e"}||{"netName":"GND","layerId":1,"width":0.2,"name":"GND_TOP","order":1,
  "path":[["R",3800,2800,1600,1200,0,0]],"pourType":{"pourType":"SOLID","fineness":8},"keepIsland":false, ...}
```

五条实测结论（W8）：

1. **`PAD.hole` 落盘是对象**（`{"holeType","width","height","cornerRadius"}`），而 API
   `create` 收的是数组 `['ROUND', 35]`。解析器两种都要吃，否则通孔焊盘的孔径永远是 0。
2. **过孔环宽要自己算**：`ring_mil = (viaDiameter - holeDiameter) / 2`。关联网表后它是
   「这块板能不能打」最直接的一个数，所以直接进 IR，不留给规则层各算一遍。
3. **`POUR.width` 不能当线宽用**：请求 `lineWidth=10`（mil），落盘 `width` 是 `0.2`，
   看起来是另一套单位（且画布会按生效值重写）。IR 只保留原始 `path` 与填充方式，不比这个宽度。
4. **`POUR.order` 也不是请求值**：请求 `pourPriority=5`，落盘 `order=1`——画布按同层顺序重排，
   API 文档也明说返回值取自画布实际生效值。所以「优先级变化」不作为门禁判据。
5. **覆铜只解析边框（`POUR`），不解析填充结果（`POURED`）**。填充几何随重算变化，
   比它等于每次保存都报一堆假变更。

## 已知未覆盖（W8 边界）

1. 多部件器件（一个符号多个 PART）：`part_id` 已保留，但「同一位号的各部件归并」尚未实现。
2. PCB 侧覆盖走线、铜层、独立焊盘、过孔、覆铜边框。**器件自带焊盘**（在 `BLOB` 里）、
   禁止区域（`REGION`）、丝印、泪滴、阻抗规则尚未进 IR。
3. `.eprj2`：文本路径不支持（二进制单库），只能走引擎路径。


