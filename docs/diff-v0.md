# 差分契约：语义化变更事件（boardgate-diff/0.1）

差分层吃两份 IR 快照，吐一组**确定性**变更事件。规则层只判断这些事件的组合，AI 层只负责把事件说成人话。
这一层不允许有「感觉差不多就报一条」的模糊判断，每条事件都必须能回到两个工程里的具体对象。

## 比对对象与稳定键

| 对象 | 键 | 备注 |
|---|---|---|
| 图页 | `sheets[].uuid` | 页名可重名，不能用名字 |
| 器件 | `component.key = <sheet_uuid>/<id>` | 图元 id 在一页内唯一 |
| 网络 | `net.name` | 名字是设计师给的语义 id，改名即事件 |

器件在这一层排除了图框/标题栏（`Component.drawing`），否则每次保存都会因图框属性变化产出噪声。

## 事件类型

| kind | 默认严重度 | 触发条件 | 载荷 |
|---|---|---|---|
| `sheet_added` / `sheet_removed` | info / warn | 图页 uuid 增减 | 图页名、器件数 |
| `component_added` | info | 新版有、旧版无（且不是重新识别） | ref / value / footprint |
| `component_removed` | **block** | 旧版有、新版无 | 同上 |
| `component_modified` | warn | 两侧键相同，电气身份字段变化 | before/after 字段字典 |
| `component_renamed` | warn | 两侧键相同、位号变了 | before/after 位号 |
| `component_reidentified` | info | 位号相同但图元 id 变了 | 两侧 id |
| `net_added` / `net_removed` | info / **block** | 网络名增减 | 引脚清单 |
| `net_renamed` | warn | 一删一增且引脚集合完全相同 | 引脚清单 |
| `net_pins_changed` | warn | 同名网络引脚集合变化 | 两侧引脚清单 |
| `pin_disconnected` | warn | 引脚曾属于某网络，现在不属于任何网络（器件还在） | 原网络名 |
| `connectivity_unavailable` | info | 有一侧没网表 | 两侧 nets 数量 |

严重度是**默认值**，规则层可以按项目策略抬高或压低（例如「删器件一律 block」只适用于成品板，样机阶段可降为 warn）。

## 四条判定纪律

1. **电气身份字段才参与修改判定**：`ref` / `value` / `device_uuid` / `footprint_name` / `part_id`。
   `attrs` 全量变化（模板字段、@Update Date、坐标）不进事件。
2. **可选字段一侧缺失时记「未比对」，不记变更**。客户端改值会把整张业务属性表写实（库默认 0603、
   3D 模型标题被物化进工程），若直接比就会凭空报出「封装 None → 0603」。这类事件进 `notes`，
   让评审知道「这里有一处看不清」，而不是让规则误拦。
3. **id 变了不等于器件换了**。删除后重建、另存副本都会改写图元 id；同一位号在两侧都只出现一次时
   判为 `component_reidentified`，避免把「重建」渲染成「删一个加一个」。
4. **连通性只有两侧都有网表才比**。缺一侧就发 `connectivity_unavailable` 并跳过全部网络事件——
   宁可少判，不可误判。

## 输出

```jsonc
{
  "schema": "boardgate-diff/0.1",
  "old": { "project": "...", "root": "...", "index_sha256": "..." },
  "new": { ... },
  "summary": { "counts": {"block":1,"warn":4,"info":1}, "kinds": {...} },
  "notes": ["..."],
  "events": [
    { "kind": "component_removed", "severity": "block",
      "object_key": "<sheet_uuid>/<id>",
      "summary": "删除器件 C1（100nF，封装未标注）",
      "before": {"ref":"C1","value":"100nF","footprint":null},
      "after": null,
      "evidence": {"sheet_uuid":"...","symbol":"CapAcitance"} }
  ],
  "changes": 6
}
```

`summary` 与 `events` 用于机器判断，`DiffResult.markdown()` 产出给人读的 PR 评论骨架。

## 命令

```bash
boardgate diff old/ new/ --netlist-old old.Protel2.txt --netlist-new new.Protel2.txt -o diff.json
boardgate diff old/ new/ --format md                    # 给人看的版本
boardgate diff old/ new/ --fail-on block; echo $?       # CI 用：命中阻断级事件退 1
```

退出码：`0` 通过；`1` 命中 `--fail-on` 阈值；`2` 解析失败（工程或网表读不进来）。
