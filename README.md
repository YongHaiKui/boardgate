# 板鉴 · BoardGate

**给 `.eprj3` 工程做合并前门禁：让硬件设计像软件一样，在 PR 阶段被拦住。**

#嘉立创EDA AI生态热身赛

---

## 这是什么

硬件团队没有 CI。改一版板子，`.eprj3` 提交上去，`git diff` 出来是几万行看不懂的字段重排，PR 没法评审。漏删一个去耦电容、把 `VBAT` 网络名改了导致固件宏对不上、封装从 0402 改成 0603 忘了同步钢网——这些错只能等打样回来才发现，一次三天以上。

BoardGate 把 `.eprj3` 摊平成可比对的结构，输出语义化变更事件，再用一组规则在合并前做拦截：

```
## 🔴 设计门禁 · BoardGate：2 阻断 / 3 警告 / 0 提示

阻断
- `R001` 删除器件 C1（100nF）→ 身份 Unique ID 随删除销毁，PCB 关联会断
- `R002` GND 去耦被清空：C1 消失（1 → 0）

警告
- `R003` R2 值变更：10k → 4.7k，需复核阻抗并同步 BOM/丝印
- `R009` BOM 规格变了：R3/R17/R18 value '1k' → '2.2k'

提示
- `R009` BOM 新增料：C24（Device_C 1u）
```

（上面这段是本仓库夹具跑出来的真实输出，不是示意；BOM 那两条要传 `--bom-old/--bom-new`。）

## 演示视频（71 秒）

[`demo/boardgate-demo.mp4`](demo/boardgate-demo.mp4) —— 四段：`boardgate demo` 跑真实两版夹具、PCB 侧门禁拦住过孔环宽与覆铜删除、GitHub PR 里 `github-actions[bot]` 自动回帖判定、规则与单测的可复现性。视频里所有输出都取自仓库里已提交的 `evidence/` 产物，脚本在 `tools/make_demo_video.py`（Pillow 渲染 + ffmpeg 编码，可重出）。

真 PR 的实况：https://github.com/YongHaiKui/boardgate/pull/3 —— 判 **block**，bot 评论内容与 README 示例一致，`gate` 检查为红。仓库变量 `BOARDGATE_PROJECT` / `BOARDGATE_NETLIST_OLD` / `BOARDGATE_NETLIST_NEW` 指向 `projects/sample_board`，换成你自己的工程目录即可复刻。

## 三层结构

| 层 | 做什么 | 是否需要桌面客户端 |
|---|---|---|
| 解析 | `.eprj3` → 规范化中间表示（器件表 / 网络表 / PCB 拓扑 / BOM / DRC） | 否 |
| 差分 | 两个 commit 的 IR 比对 → 语义化变更事件 | 否 |
| 门禁 | 规则引擎 + GitHub Actions + PR 评论 | 否（DRC 导出环节需客户端） |

判定链是 `IR → 差分事件 → 规则 finding → verdict(block/warn/pass)`，每一层都是纯函数、有单测、结论可复现。`boardgate demo` 用仓库自带的两版真实工程把这条链跑通，评委不需要装嘉立创EDA客户端。

除 PR 门禁外还有两条旁路：`boardgate audit`（整板体检，判当前版本的绝对状态）与 `boardgate bom`（两版 BOM 差分，客户端导出的 csv 直读）。

**AI 只做叙述，不做判定。** 判定交给确定性规则与 DRC 工具，保证结论可复现、不漏判、不臆造；模型负责把变更翻成可读 changelog、解释拦截原因、检索历史相似变更。

## 快速开始

解析层已可独立运行，纯离线、无第三方依赖：

```bash
python -m pip install -e .          # 或者直接 PYTHONPATH=src python -m boardgate parse ...
boardgate parse path/to/Project.eprj3 -o ir.json
boardgate netlist netlist.txt        # 单独看引擎导出的网表结构
python -m unittest discover -s tests -v
```

输出示例（对 `tests/fixtures/w2_component`）：

```json
{"out": "ir.json", "sheets": 2, "components": 2, "netlabels": 0, "wires": 0, "warnings": 0}
```

要让 IR 带上连通性，把引擎导出的网表一起喂进去（`nets` 才会非空，网络类规则才不会降级）：

```bash
boardgate parse tests/fixtures/w3_sample \
  --netlist tests/fixtures/w3_sample/netlist-truth.Protel2.txt -o ir.json
# {"out": "ir.json", "sheets": 1, "components": 4, "electrical_components": 3,
#  "netlabels": 0, "wires": 5, "nets": 3, "warnings": 0}
```

比对两版工程，输出语义化变更事件（第三个可运行示例）：

```bash
boardgate diff tests/fixtures/w3_sample tests/fixtures/w3_changed \
  --netlist-old tests/fixtures/w3_sample/netlist-truth.Protel2.txt \
  --netlist-new tests/fixtures/w3_changed/netlist-truth.Protel2.txt --format md
```

```
设计变更：1 阻断 / 4 警告 / 1 记录

**阻断**
- 删除器件 C1（100nF，封装未标注）

**警告**
- R2 修改：值 10k → 4.7k
- 网络 3V3 引脚变化：加入 R3-1
- 网络 A 引脚变化：离开 C1-1
- 网络 GND 引脚变化：离开 C1-2；加入 R3-2

**记录**
- 新增器件 R3（10k，封装未标注）
```

`--fail-on block` 会在命中阻断级事件时以退出码 1 结束，可直接当 CI 的拦截开关。

规则门禁（第四个可运行示例，仓库自带夹具，**不需要桌面客户端**）：

```bash
boardgate demo
```

```
## 🔴 设计门禁 · BoardGate（演示：真实两版工程）：2 阻断 / 1 警告 / 0 提示

**阻断**
- `R001` **删除器件**：删除器件 C1（100nF，封装未标注）；器件身份（Unique ID）随删除销毁，PCB 关联会断，需走 replace 而非 remove + add。
- `R002` **GND 去耦被清空**：GND 上的去耦电容 C1 全部消失（1 → 0），电源阻抗在该节点失去旁路，需确认是否有意为之。

**警告**
- `R003` **R2 值变更**：R2 修改：值 10k → 4.7k；影响阻抗/时间常数，需复核并同步 BOM 与丝印。

_判定由确定性规则产出，模型不参与；结论可复现。verdict = `block`_
```

对真实工程跑门禁（CI 用法，命中阻断时退出码 1）：

```bash
boardgate gate base/ head/ --netlist-old base/netlist.txt --netlist-new head/netlist.txt -o gate.md
boardgate gate base/ head/ --format json            # 给机器消费
```

`.github/workflows/boardgate.yml` 是可直接用的 Actions 模板：

- `selftest`：单元测试 + 整板体检 + BOM 差分 + PCB 两版门禁 + `boardgate demo`，任何 PR 都跑，无需配置；
- `gate`：配置了仓库变量 `BOARDGATE_PROJECT`（工程相对路径）与两版网表（`BOARDGATE_NETLIST_OLD` / `BOARDGATE_NETLIST_NEW`）后，拿 base 分支的 archive 与 head 逐条比对，**把判定 `gh pr comment` 贴回 PR**（带 `<!-- boardgate:gate -->` 标记，重复运行编辑同一条，不刷屏），最后按结论 `exit 1` 让检查变红。

规则表与加规则的写法见 `docs/rules-v0.md`。

整板体检（另一条入口：不看变更，只看当前这版）：

```bash
boardgate audit tests/fixtures/w3_sample --netlist tests/fixtures/w3_sample/netlist-truth.Protel2.txt
```

```
## 🟡 整板体检 · BoardGate：0 阻断 / 1 警告 / 0 提示

**警告**
- `A001` **3V3 无去耦电容**：3V3 上挂了 R1，但没有一个电容做旁路。
```

注意它和门禁结论可以不同：`gate` 对「一直如此」的毛病不吭声，`audit` 会列出来。所以 `audit` 默认只报告，要拦加 `--fail-on warn|block`。

BOM 差分（客户端导出的真实 BOM，UTF-16LE / tab 分隔）：

```bash
boardgate bom tests/fixtures/bom_eis_v1.csv tests/fixtures/bom_eis_v2.csv
```

```
BOM 变更：5 项（29 行 → 29 行）

⚠ `bom_part_removed` 位号 C2（Device_C 22u）在新版 BOM 中消失
· `bom_part_added` 位号 C24（Device_C 1u）为新版新增料
⚠ `bom_spec_changed` 位号 R17 规格变更：value '1k' → '2.2k'
⚠ `bom_spec_changed` 位号 R18 规格变更：value '1k' → '2.2k'
⚠ `bom_spec_changed` 位号 R3 规格变更：value '1k' → '2.2k'
```

把 BOM 接进门禁：`boardgate gate old/ new/ --bom-old a.csv --bom-new b.csv`，差异会变成 `R009` 的警告。

PCB 侧（`.epcb2` 的铜层与走线，走线身份按几何 `(net, layer, start, end)` 对齐）：

```bash
boardgate gate tests/fixtures/w7_pcb tests/fixtures/w7_pcb_changed \
  --netlist-old tests/fixtures/w7_pcb/netlist-truth.Protel2.txt \
  --netlist-new tests/fixtures/w7_pcb_changed/netlist-truth.Protel2.txt
```

```
## 🔴 设计门禁 · BoardGate：1 阻断 / 1 警告 / 0 提示

**阻断**
- `R010` **走线改细到工艺下限以下**：走线 3V3 L1 宽度 6 → 4 mil；线宽变细会抬升电流密度与阻抗，需确认载流与工艺余量。

**警告**
- `R010` **走线改细**：走线 GND L1 宽度 10 → 8 mil；线宽变细会抬升电流密度与阻抗，需确认载流与工艺余量。
```

同一对夹具的整板体检（`A006` 抓低于工艺下限的走线）：

```bash
boardgate audit tests/fixtures/w7_pcb_changed --netlist tests/fixtures/w7_pcb_changed/netlist-truth.Protel2.txt
```

```
- `A006` **走线低于工艺下限**：1 条走线宽度小于 6 mil（3V3 L1 4mil），嘉立创常规工艺做不出来或需加价。
```

焊盘 / 过孔 / 覆铜（`.epcb2` 的 `PAD` / `VIA` / `POUR` 记录）：

```bash
boardgate gate tests/fixtures/w8_pcb tests/fixtures/w8_pcb_changed \
  --netlist-old tests/fixtures/w8_pcb/netlist-truth.Protel2.txt \
  --netlist-new tests/fixtures/w8_pcb_changed/netlist-truth.Protel2.txt
```

```
## 🔴 设计门禁 · BoardGate：1 阻断 / 1 警告 / 0 提示

**阻断**
- `R012` **过孔环宽不足**：过孔 GND 孔径 20→20 / 外径 40→28 mil（环宽 10 → 4 mil）；环宽低于 5 mil 时打样做不出可靠焊环，改小过孔要重新算载流与工艺余量。

**警告**
- `R013` **覆铜被删除**：删除覆铜 GND_TOP L1（原网络 GND）；地平面少一块会改变回流路径与屏蔽效果，确认是重构还是误删。
```

同一对夹具的整板体检会报 `A008`（环宽 4mil）与 `A001`（3V3 / GND 无去耦电容）。

IR 字段定义见 `docs/ir-v0.md`，差分事件契约见 `docs/diff-v0.md`。

## 状态

**W1 地基验证；W2 解析层；W3 夹具与连通性真值；W4 差分引擎；W5 规则门禁；W6 整板体检（A001–A005）+ BOM 层（真实导出格式解析 + R009 + 两版夹具）；W7 PCB 侧（`.epcb2` 走线与铜层解析 + 4 类 PCB 差分事件 + R010/R011 + A006/A007）；W8 PCB 图元（焊盘 / 过孔 / 覆铜进 IR + 8 类新差分事件 + R012/R013 + A008/A009/A010）均已落地，93 条单测通过。** 进度与阻塞项见 `evidence/W1/`…`evidence/W8/`。

已知约束：

- CLI 需要嘉立创EDA专业版 **v4.1.70+**（Source API 4.1.83+、落盘等待 4.1.106+、画布一致性 4.1.118+）。
- 读取侧对 `.eprj2` / `.eprj3` 双格式通用；`.eprj2 → .eprj3` 无可编程转换路径，转换属 GUI 一次性动作，不在 CI 承诺范围内。
- 文本解析路径拿不到真实连通性，`nets` 恒为空；涉及网络的规则在离线模式下降级为 `skipped`，不默认通过。要拿到连通性必须并引擎导出的网表（`--netlist`）。
- 客户端生成的 `.esch2` 里导线几何与网络名是分开存的：几何在 `LINE` 记录（`lineGroup` 指回 `WIRE` id），网络名在 `WIRE` 的 `NET` 属性上。解析器已按这个形状处理。
- `.epcb2` 的 `LINE` 记录里 `width` 单位是 **mil**，`netName` 直接写在载荷里；铜层必须按「`layerType ∈ {TOP, BOTTOM, INNER*, SIGNAL*}` 且 `use=true`」判定（实测 `LAYER` 表把 1–361 全列出来，只有 `use` 为真的那几层才是真铜）。
- PCB 侧覆盖走线、铜层、独立焊盘、过孔、覆铜边框；器件自带焊盘（在 BLOB 里）、禁止区域、泪滴、阻抗规则尚未进 IR。
- `PAD` 的 `hole` 落盘是对象（`{"holeType","width",...}`）而 API 入参是数组 `["ROUND",35]`，解析器两种都吃；`POUR.width` 与 `order` 是画布生效值（请求 `lineWidth=10` 落盘 `0.2`、请求优先级 5 落盘 1），不做判据。

## 测试样例

`samples/legacy/EIS Board.eprj2` —— 真实电化学工作站板卡工程（作者授权公开），用于验证双格式读取与导出基线，详见 `samples/README.md`。

`tests/fixtures/w1_sample`、`tests/fixtures/w2_component` —— W1 真实工程目录与在其上注入位号的最小夹具（夹具已过官方 `format validate`，可用 `tools/make_component_fixture.py` 复现）。

`tests/fixtures/w3_sample` —— 用 Source API 造的真实 `.eprj3` 工程：R1/R2/C1 三个系统库器件（10k / 10k / 100nF）+ 5 段导线 + 3 个网络（`3V3` / `A` / `GND`），并附引擎导出的 `netlist-truth.Protel2.txt` 作为连通性真值。三条网络分别是 `A = {R1-2, R2-1, C1-1}`、`3V3 = {R1-1}`、`GND = {R2-2, C1-2}`，文本路径解析结果必须与网表逐条对上。

`tests/fixtures/w3_changed` —— 同一块板子的下一版，三处真实设计动作（都走 API 不是手改文本）：R2 值 10k → 4.7k、删除 C1（连带它的两段导线）、新增 R3 接 `3V3` 与 `GND`。它与 `w3_sample` 构成差分回归的唯一真值对。



`tests/fixtures/bom_eis_v1.csv` / `bom_eis_v2.csv` —— 由客户端 `sch_ManufactureData.getBomFile(name,'csv')` 从上面那块 EIS 板真实导出的 BOM（UTF-16LE、tab 分隔、10 列、29 行料号），v2 由 `tools/make_bom_fixture.py` 派生（删 C2、R3 组 1k→2.2k、加 C24），用于 BOM 差分与 `R009` 的回归。

`tests/fixtures/w7_pcb` / `w7_pcb_changed` —— 在 `w3_changed` 上把 PCB 真正画起来的夹具：v1 用 `pcb_PrimitiveLine.create` 画三条走线（`3V3` 6mil / `GND` 10mil / `A` 20mil，均在顶层 L1，铜层 2 层）；v2 用 `modify` 改细（`3V3` → 4mil、`GND` → 8mil）并用 `create` 在底层新增一条 `GND` 12mil。两版都由客户端落盘，不是手写文本，用于 `R010`/`R011` 与 `A006`/`A007` 的回归。

`tests/fixtures/w8_pcb` / `w8_pcb_changed` —— 在 `w7_pcb` 上继续加图元：v1 加了顶层贴片焊盘 `1`（60×60mil，`3V3`）、多层通孔焊盘 `2`（80×80mil、孔 35mil 金属化，`GND`）、一个 `GND` 过孔（孔径 20 / 外径 40，环宽 10mil）和一个顶层 `GND` 覆铜 `GND_TOP`（实心填充）；v2 用 `modify` 把焊盘 `1` 改挂 `GND`、把过孔外径改到 28mil（环宽 10 → **4mil**），`create` 一个 `3V3` 过孔，并 `delete` 掉覆铜。用于 `R012`/`R013` 与 `A008`/`A009`/`A010` 的回归。



## 许可

MIT



