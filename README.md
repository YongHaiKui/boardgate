# 板鉴 · BoardGate

**给 `.eprj3` 工程做合并前门禁：让硬件设计像软件一样，在 PR 阶段被拦住。**

#嘉立创EDA AI生态热身赛

---

## 这是什么

硬件团队没有 CI。改一版板子，`.eprj3` 提交上去，`git diff` 出来是几万行看不懂的字段重排，PR 没法评审。漏删一个去耦电容、把 `VBAT` 网络名改了导致固件宏对不上、封装从 0402 改成 0603 忘了同步钢网——这些错只能等打样回来才发现，一次三天以上。

BoardGate 把 `.eprj3` 摊平成可比对的结构，输出语义化变更事件，再用一组规则在合并前做拦截：

```
## 🟡 设计门禁：1 项阻断 / 2 项警告

阻断
- C12、C15（100nF）被删除 → 3.3V 去耦比 6:1 → 4:1，低于阈值 5:1

警告
- 网络 VBAT 改名为 VBAT_SW → 固件宏 BOARD_VBAT_EN 需同步修改
- BOM 成本 12.40 → 14.20 元（+14.5%）

变更摘要
- 新增 U3 (TPS63020)，封装 QFN-14
- DRC：0 处（无新增）
```

## 三层结构

| 层 | 做什么 | 是否需要桌面客户端 |
|---|---|---|
| 解析 | `.eprj3` → 规范化中间表示（器件表 / 网络表 / PCB 拓扑 / BOM / DRC） | 否 |
| 差分 | 两个 commit 的 IR 比对 → 语义化变更事件 | 否 |
| 门禁 | 规则引擎 + GitHub Actions + PR 评论 | 否（DRC 导出环节需客户端） |

**AI 只做叙述，不做判定。** 判定交给确定性规则与 DRC 工具，保证结论可复现、不漏判、不臆造；模型负责把变更翻成可读 changelog、解释拦截原因、检索历史相似变更。

## 快速开始

解析层已可独立运行，纯离线、无第三方依赖：

```bash
python -m pip install -e .          # 或者直接 PYTHONPATH=src python -m boardgate parse ...
boardgate parse path/to/Project.eprj3 -o ir.json
python -m unittest discover -s tests -v
```

输出示例（对 `tests/fixtures/w2_component`）：

```json
{"out": "ir.json", "sheets": 2, "components": 2, "netlabels": 0, "wires": 0, "warnings": 0}
```

IR 字段定义与稳定键规则见 `docs/ir-v0.md`。

## 状态

**W1 地基验证通过；W2 解析层落地。** 进度与阻塞项见 `evidence/W1/`、`evidence/W2/`。

已知约束：

- CLI 需要嘉立创EDA专业版 **v4.1.70+**（Source API 4.1.83+、落盘等待 4.1.106+、画布一致性 4.1.118+）。
- 读取侧对 `.eprj2` / `.eprj3` 双格式通用；`.eprj2 → .eprj3` 无可编程转换路径，转换属 GUI 一次性动作，不在 CI 承诺范围内。
- 文本解析路径拿不到真实连通性，`nets` 恒为空；涉及网络的规则在离线模式下降级为 `skipped`，不默认通过。

## 测试样例

`samples/legacy/EIS Board.eprj2` —— 真实电化学工作站板卡工程（作者授权公开），用于验证双格式读取与导出基线，详见 `samples/README.md`。

`tests/fixtures/w1_sample`、`tests/fixtures/w2_component` —— W1 真实工程目录与在其上注入位号的最小夹具（夹具已过官方 `format validate`，可用 `tools/make_component_fixture.py` 复现）。


## 许可

MIT
