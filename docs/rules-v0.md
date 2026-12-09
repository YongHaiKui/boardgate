# 规则门禁：从变更事件到「拦不拦」（boardgate-gate/0.1）

规则层的输入是差分事件（`boardgate-diff/0.1`）与两份 IR 快照，输出是**结论 + 理由**。
所有判定都是确定性函数：同样的输入永远同样的输出，没有模型参与，可复现、可单测。

## 只判变更，不做体检

PR 门禁要回答的是「**这次合并**引入了什么」，不是「这块板子历来所有的毛病」。
所以规则都挂在差分事件上：没有事件就没有判定。整板体检（字符密度、丝印、叠层预算这类）
属于另一个入口（`--audit`），不在本层。

## 现有规则

| ID | 标题 | 触发 | 默认严重度 | 为什么 |
|---|---|---|---|---|
| R001 | 禁止在合并中删除器件 | `component_removed` | **block** | 删除会销毁 `Unique ID`，与 PCB 的关联断掉；确需变更型号应走 `replace` |
| R002 | 电源/地网络去耦不得清空 | `net_pins_changed` / `net_removed` 命中电源或地网络 | 清空=**block**，减少=warn | 去耦电容掉 0 等于该节点失去旁路，打样回来才发现 |
| R003 | 无源器件值变更需复核 | `component_modified` 含 `value` | 电容/电阻=warn，其余=info | 值变化会改阻抗与时间常数，且必须同步 BOM/丝印 |
| R004 | 封装变更需同步钢网 | `component_modified` 含 `footprint_name` | warn | 封装从 0402 改 0603，钢网开孔与贴装都得跟着变 |
| R005 | 网络改名要同步固件与丝印 | `net_renamed` / `net_removed` | warn | 固件宏、测试点标注引用旧名会静默失配 |
| R006 | 网表必须与原理图同版 | `netlist_only_refs` 非空 → block；缺网表 → info | block / info | 用错版网表判定连通性比不判更危险；缺网表必须显式降级 |
| R007 | 引脚不得悬空 | `pin_disconnected` | warn | 确认是刻意 NC 还是漏连 |
| R008 | 位号不得重复 | 新版电气器件位号重复 | **block** | 重名位号会让 BOM 与贴片位号表直接冲突 |
| R009 | BOM 必须跟着工程一起改 | 传入 `--bom-old/--bom-new` 时比较两版 BOM | 少料/规格变=warn，新增=info | BOM 是采购与贴片的唯一依据；规格漂移不报会直接贴错料 |
| R010 | 走线不得改细到工艺下限以下 | `pcb_track_width_changed` 且新宽 < 旧宽 | 低于 6mil=**block**，其余=warn | 线宽变细抬升电流密度与阻抗；嘉立创常规工艺下限 6mil（2 层 / 1oz），做不出来就是白打 |
| R011 | 铜层数变化要重报打样 | `pcb_copper_layers_changed` | warn | 层数变了叠层参数与打样报价整体失效，必须先对账再合并 |
| R012 | 过孔环宽不得低于工艺下限 | `pcb_via_size_changed` / `pcb_via_added`，按新环宽判 | 环宽 < 5mil=**block**，其余尺寸变更=warn | 环宽 = (外径-孔径)/2，低于 5mil 时打样焊环会断，且改小过孔通常伴随着载流重算 |
| R013 | 铺铜变更要复核回流 | `pcb_pour_removed` / `pcb_pour_net_changed` / `pcb_pour_layer_changed` | warn | 地平面少一块或换了网络/层，回流路径与屏蔽效果都会变；这是「看得见但没人审」的典型改动 |

电源网络识别：名字命中 `VCC/VDD/VBAT/VBUS/3V3/5V/12V/1V8/2V5` 或形如 `+12V`；
地网络是 `GND/AGND/DGND/VSS`。器件粗分类（cap/res/other）依据符号名与值文本，
因为离线文本路径拿不到官方器件类别字段。

## 结论

```
block  ← 存在任一 block 级 finding（CI 退出码 1）
warn   ← 无 block，但有 warn
pass   ← 只剩 info 或无 finding
```

`--exit-zero` 可以只出报告不拦（用于先灰度上线，观察误拦率）。

## 降级纪律

连通性只有两侧都有网表才判。缺一侧时 R002/R007 全部跳过，R006 出一条 info
「连通性未比对」。**降级必须是显式的**：报告里看得见，而不是默认通过。

## 加一条规则

```python
@rule("R009", "标题")
def rule_xxx(ctx: RuleContext) -> list[Finding]:
    return [Finding("R009", WARN, "标题", "人话解释", ["事件kind"], [对象键]) for e in ctx.events("...")]
```

写进 `src/boardgate/rules.py` 即自动注册；再补一条单测（真值对或 deepcopy 造边界）即可。

## 整板体检（audit，另一条入口）

`gate` 只判变更，`audit` 判当前版本的绝对状态，同一块板子两个入口结论可以不同。规则在 `src/boardgate/audit.py`：

| ID | 标题 | 判据 | 严重度 |
|---|---|---|---|
| A001 | 电源/地网络必须有去耦电容 | 该网络上挂了非电容器件却 0 个电容 | warn |
| A002 | 位号不得重复 | 电气器件位号重复 | block |
| A003 | 电气器件必须有值 | `value` 为空 | warn |
| A004 | 导线必须归属网络 | 导线的 `net` 为空 | warn |
| A005 | 网表必须与原理图同版 | `netlist_only_refs` 非空 | block |
| A006 | 走线宽度不得低于工艺下限 | 任一条走线 `width < 6mil` | warn |
| A007 | 原理图网络在 PCB 上必须有走线 | PCB 已有 ≥1 条走线，而某原理图网络 0 条 | warn |
| A008 | 过孔环宽不得低于工艺下限 | 任一个过孔 `ring < 5mil` | warn |
| A009 | 覆铜网络必须在原理图里存在 | 覆铜网络不在网表里；**没并网表时不判** | warn |
| A010 | 焊盘必须归属网络 | 独立焊盘 `net` 为空 | warn |

默认只报告（`verdict` 给 warn/block，退出码仍 0）；要拦用 `--fail-on warn|block`。
`audit` 遇到没有网表时直接跳过网络类规则，不假装通过——这条与 `gate` 一致。

## BOM 层

`boardgate bom old.csv new.csv` 直接出两版 BOM 的差异，`gate --bom-old/--bom-new` 则把差异接进 R009。
BOM 由客户端 `sch_ManufactureData.getBomFile(name,'csv')` 导出，实测为 **UTF-16LE + tab 分隔**，
10 列（`No. Quantity Comment Designator Footprint Value Manufacturer Part Manufacturer Supplier Part Supplier`），
**没有单价**，因此本层只做结构比对，不做金额估算。判据按位号展开：位号是业务主键。

## 输出

```bash
boardgate gate old/ new/ --netlist-old a.txt --netlist-new b.txt -o gate.md   # 默认 md
boardgate gate old/ new/ --bom-old a.csv --bom-new b.csv                     # 加 BOM 判定
boardgate gate old/ new/ --format json                                        # 机器消费
boardgate audit proj/ --netlist n.txt --fail-on warn                          # 整板体检
boardgate bom a.csv b.csv                                                     # 只比 BOM
boardgate demo                                                               # 用仓库夹具跑，无需客户端
```

`markdown()` 产出的就是可以直接贴到 PR 评论里的那段（含阻断/警告/提示三档与实际 verdict）。

