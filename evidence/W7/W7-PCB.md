# W7：PCB 侧（铜层与走线）

## 目标

把门禁从「原理图 + BOM」推到「板子真的画出来了没有、线宽是否还在工艺范围内」。
这一步决定了门禁能不能挡住「原理图没问题、但打样做不出来」的那类合并。

## 做法

现有夹具都不含真实 PCB（`w1_sample` / `w3_sample` 的 `PCB1.epcb2` 只有 314 B 的
`DOCHEAD + META`），所以先用客户端真画一遍，再解析。

1. 复制 `tests/fixtures/w3_changed` 到 `%TEMP%\lceda\w7src`，`open --headless true` 开会话。
2. `openDocument(pcb.uuid)` + `waitForDocumentReady`（**必须先开文档**，否则
   `pcb_PrimitiveLine.create` 报「指定的主题消息在对应的画布内没有相关订阅」）。
3. `pcb_PrimitiveLine.create(net, layer, x1, y1, x2, y2, width, locked)` 画三条线：
   `3V3` 6mil、`GND` 10mil、`A` 20mil，全在 L1。`pcb_Document.save()` 后
   `PCB1.epcb2` 从 314 B 涨到 32,802 B。
4. 同一会话上做第二版：`pcb_PrimitiveLine.modify(id, {lineWidth})` 把 `3V3` 改到 4mil、
   `GND` 改到 8mil，再 `create('GND', 2, ...)` 在底层加一条 12mil（几何是新的）。
   落盘后 33,005 B。
5. 两版分别复制为 `tests/fixtures/w7_pcb`、`tests/fixtures/w7_pcb_changed`。

脚本：`raw/stage12a_probe.js`（API 探测）、`raw/stage12b_w7_tracks.js`（画 v1）、
`raw/stage12c_w7_v2.js`（改 v2）。v2 的返回值见 `raw/invoke-w7v2.json`。

## `.epcb2` 结构（158 条记录实测）

与 `.esch2` 同构：`{"type","ticket","id"}||载荷`，但 id 是复合数组而非随机串。

```json
{"type":"LINE","ticket":567,"id":"db0746cb4fb7e15d"}||{"partitionId":"","groupId":0,
 "netName":"3V3","layerId":1,"startX":2000,"startY":3000,"endX":3200,"endY":3000,
 "width":6,"locked":false,"zIndex":-1}
```

- **`width` 单位是 mil**；夹具里的 6/10/20 就是 6/10/20 mil，无换算。
- **网络名在 `LINE` 载荷里**（`netName`），不像原理图要回指 `WIRE` 的 `NET` 属性。
- 其它记录类型：`CANVAS`、`RULE`、`RULE_TEMPLATE`、`NET`、`PRIMITIVE`、`LAYER`、
  `LAYER_PHYS`、`SILK_OPTS`、`ACTIVE_LAYER`、`DOCHEAD`、`META`。

## 铜层判定（踩过的坑）

`LAYER` 记录把 1–361 全部列出，其中：

| layerId | layerType | 说明 |
|---|---|---|
| 1 / 2 | TOP / BOTTOM | 顶层 / 底层，`use=true` |
| 3–10 | SILK/MAST/SOLDER/PASTE/ASSEMBLY/DOCUMENT/MECHANICAL | 非铜 |
| 11 | OUTLINE | 板框 |
| 12 / 13 / 14 | MULTI / DOCUMENT / MECHANICAL | 非铜 |
| 15–46 | **SIGNAL1…SIGNAL32** | 内层信号铜，仅 15 起 `use=false` |
| 47 起 | HOLE / SUBSTRATE … | 孔与基材 |

初版只认 `TOP/BOTTOM/INNER*`，会把 `SIGNAL*` 漏掉；正确判据是
`layerType ∈ {TOP, BOTTOM, INNER*, SIGNAL*}` **且** `use = true`。当前夹具解析出 2 层。

## 差分与规则

4 类事件（`boardgate-diff/0.1` 增量）：

| kind | 严重度 | 判据 |
|---|---|---|
| `pcb_copper_layers_changed` | warn | 在用铜层数变化 |
| `pcb_track_added` | info | 几何键 `(net, layer, start, end)` 新增 |
| `pcb_track_removed` | warn | 几何键消失 |
| `pcb_track_width_changed` | warn | 同几何键、`width` 变化 |

规则：`R010`（改细 → warn；新宽 < 6mil → **block**）、`R011`（铜层数变化 → warn）。
体检：`A006`（任一条线 < 6mil → warn）、`A007`（PCB 已有走线时，原理图网络在 PCB 上 0 条 → warn）。

## 实测结果

`raw/diff.md`（两版差分）：

```
设计变更：0 阻断 / 2 警告 / 2 记录

**警告**
- 走线 3V3 L1 宽度 6 → 4 mil
- 走线 GND L1 宽度 10 → 8 mil

**记录**
- 新增走线 GND L2 宽度 12 mil
```

`raw/gate.md`（带网表的门禁，退出码 1）：

```
## 🔴 设计门禁 · BoardGate：1 阻断 / 1 警告 / 0 提示
- `R010` 走线改细到工艺下限以下：走线 3V3 L1 宽度 6 → 4 mil
- `R010` 走线改细：走线 GND L1 宽度 10 → 8 mil
```

`raw/audit.md`（v2 整板体检：A006 命中，A007 因三条网络都有走线而不报）。

`raw/ir-w7.json` 是 v2 的 IR（`boardgate-ir/0.3`，含 `pcb` 视图）。

## 单测

`tests/test_pcb.py` 14 条（解析 4 + 差分 4 + 规则 2 + 体检 4），全量 **76 tests OK**
（`raw/tests.txt`）。

## 新增约束

| 编号 | 约束 |
|---|---|
| C21 | `.epcb2` 的 `LINE.width` 单位是 **mil** |
| C22 | 铜层必须按 `layerType ∈ {TOP,BOTTOM,INNER*,SIGNAL*}` 且 `use=true` 判定，`SIGNAL*` 也是铜 |
| C23 | `pcb_PrimitiveLine.create` 前必须 `openDocument` + `waitForDocumentReady`，否则报「主题消息在对应画布内没有相关订阅」 |
| C24 | `dmt_EditorControl.waitForPersistReady` 不存在；PCB 落盘用 `pcb_Document.save()` |

## 遗留

- 焊盘、过孔、铺铜、阻抗线宽规则未覆盖（需先造对应图元摸清载荷）。
- `A007` 目前只在「PCB 已有走线」时判，空 PCB 不报（避免整板未布线时刷屏）；是否需要
  「PCB 未布线」单独一条 `info`，待定。
