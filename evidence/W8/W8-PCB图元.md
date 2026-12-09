# W8：PCB 图元（焊盘 / 过孔 / 覆铜）

## 目标

W7 只做到走线与铜层数，覆盖不了「这块板能不能打」的两类硬伤：

- 过孔环宽不足（外径减孔径的一半太小，打样时焊环断裂）；
- 地平面（覆铜）被悄悄删掉或换了网络，回流路径变了却没人审。

W8 把焊盘、过孔、覆铜边框解析进 IR，并配上两条门禁规则与三条体检规则。

## 做法

沿用 W7 的会话（`open --headless` + `openDocument` + `waitForDocumentReady`），在 `w7_pcb` 上继续加图元：

1. `pcb_PrimitivePad.create(1, '1', 4000, 3000, 0, ['ELLIPSE', 60, 60], '3V3', null)` —— 顶层贴片焊盘；
2. `pcb_PrimitivePad.create(12, '2', 5000, 3000, 0, ['ELLIPSE', 80, 80], 'GND', ['ROUND', 35], 0, 0, 0, true)`
   —— 多层（12）通孔焊盘，孔 35mil，金属化；
3. `pcb_PrimitiveVia.create('GND', 4000, 3600, 20, 40)` —— 孔径 20 / 外径 40，环宽 10mil；
4. `pcb_PrimitivePour.create('GND', 1, polygon, 'solid', false, 'GND_TOP', 5, 10, false)` ——
   轮廓由 `pcb_MathPolygon.createPolygon(['R', 3800, 2800, 1600, 1200, 0, 0])` 给出。

`pcb_Document.save()` 后 `PCB1.epcb2` 34,683 B（v1）→ 作为 `tests/fixtures/w8_pcb`。

第二版（`tests/fixtures/w8_pcb_changed`，34,757 B）：

- `pcb_PrimitivePad.modify(pad1, { net: 'GND' })` —— 焊盘 1 从 3V3 改挂 GND；
- `pcb_PrimitiveVia.modify(via, { diameter: 28 })` —— 外径 40 → 28，环宽 10 → **4mil**；
- `pcb_PrimitiveVia.create('3V3', 4600, 3600, 20, 40)` —— 新增一个健康过孔；
- `pcb_PrimitivePour.delete(...)` —— 删掉顶层覆铜。

脚本：`raw/stage13a_w8_v1.js`、`raw/stage13b_w8_v2.js`；返回值见 `raw/invoke-w8v1.json`、`raw/invoke-w8v2.json`。

## 载荷形状（实测）

```
{"type":"PAD","id":"b4896e73050228c5"}||{"netName":"GND","layerId":12,"num":"2","centerX":5000,"centerY":3000,
  "padAngle":0,"hole":{"holeType":"ROUND","width":35,"height":35,"cornerRadius":11.811},
  "defaultPad":{"padType":"ELLIPSE","width":80,"height":80},"plated":true,"padType":"NORMAL", ...}

{"type":"VIA","id":"3970e9a84f55622c"}||{"netName":"GND","centerX":4000,"centerY":3600,
  "holeDiameter":20,"viaDiameter":40,"viaType":"NORMAL","ruleName":"", ...}

{"type":"POUR","id":"c3772432a432179e"}||{"netName":"GND","layerId":1,"width":0.2,"name":"GND_TOP","order":1,
  "path":[["R",3800,2800,1600,1200,0,0]],"pourType":{"pourType":"SOLID","fineness":8},"keepIsland":false, ...}
```

四个坑：

- **`PAD.hole` 入参与落盘形状不同**：API 收 `['ROUND', 35]`，落盘是对象
  `{"holeType","width","height","cornerRadius"}`。首版按数组解析，通孔焊盘孔径恒为 0（C25）。
- **`POUR.width` 不是请求的 `lineWidth`**：请求 10（mil），落盘 `width` 是 `0.2`，单位另说且是画布生效值（C26）。
- **`POUR.order` 同理**：请求 `pourPriority=5`，落盘 `order=1`，画布按同层顺序重排。
  所以「优先级变化」不进判据，否则每次保存都假变更。
- **覆铜只解析边框（`POUR`）**：填充结果在 `POURED` 里，随重算变化，比它等于天天报差异。

## IR 增量（`boardgate-ir/0.4`）

`pcb` 下新增 `pads` / `vias` / `pours` 计数、`min_via_ring_mil` 与三组条目数组。
过孔环宽直接在 IR 里算好（`ring_mil = (viaDiameter - holeDiameter) / 2`），规则层不再各算一遍。

身份键：

| 图元 | 键 | 理由 |
|---|---|---|
| 焊盘 | `num@layer` | 位号+层是业务身份；同键重复时追加坐标后缀兜底 |
| 过孔 | `(net, x, y)` | 过孔没有名字，位置即身份 |
| 覆铜 | `name@layer` | 覆铜名是设计师给的语义 id |

## 差分事件（8 类新增）

`pcb_pad_added`(info) / `pcb_pad_removed`(warn) / `pcb_pad_net_changed`(warn) /
`pcb_via_added`(info) / `pcb_via_removed`(warn) / `pcb_via_size_changed`(warn) /
`pcb_pour_added`(info) / `pcb_pour_removed`(warn) /
`pcb_pour_net_changed`(warn) / `pcb_pour_layer_changed`(warn) / `pcb_pour_fill_changed`(info)

## 规则与体检

| ID | 判据 | 严重度 |
|---|---|---|
| R012 | 过孔新增/改尺寸后环宽 < 5mil | **block**；其余尺寸变更 warn |
| R013 | 覆铜被删除 / 换网络 / 换层 | warn |
| A008 | 任一过孔环宽 < 5mil | warn |
| A009 | 覆铜网络不在原理图网表里（没并网表时不判） | warn |
| A010 | 独立焊盘没有网络 | warn |

## 实测结果

`raw/diff.md`：

```
设计变更：0 阻断 / 3 警告 / 2 记录

**警告**
- 焊盘 1 L1 网络 3V3 → GND
- 过孔 GND 孔径 20→20 / 外径 40→28 mil（环宽 10 → 4 mil）
- 删除覆铜 GND_TOP L1（原网络 GND）

**记录**
- 新增过孔 3V3 孔径 20 / 外径 40 mil（环宽 10 mil）
```

`raw/gate.md`（退出码 1）：`R012` block（环宽 4mil）+ `R013` warn（覆铜被删除）。
`raw/audit.md`：`A001`×2 + `A008`（环宽 4mil）；`A009`/`A010` 在本夹具上为静默（网络都对、焊盘都有网络）。

## 单测

`tests/test_pcb.py` 从 14 条扩到 31 条（新增 17 条：解析 4 / 差分 5 / 规则 3 / 体检 5），
全仓 **93 tests OK**（`raw/tests.txt`）。

## 新增约束

| 编号 | 约束 |
|---|---|
| C25 | `PAD` 的 `hole` 落盘是对象 `{"holeType","width","height","cornerRadius"}`，与 API 入参 `['ROUND',35]` 不同构 |
| C26 | `POUR.width` / `POUR.order` 是画布生效值，与请求的 `lineWidth` / `pourPriority` 不一致，不可当判据 |
| C27 | 覆铜填充结果在独立图元 `POURED`，随重算变化，差分只比边框 `POUR` |

## 遗留

- 器件自带焊盘在 `BLOB` 里（随封装走），未解析；因此「封装焊盘与独立焊盘重复」这类问题还看不出来。
- 禁止区域（`REGION`）、泪滴、阻抗/差分对规则未覆盖。
- `A009` 依赖网表，离线单工程时静默（与 R006 的降级纪律一致）。
