# 样例工程

## `legacy/EIS Board.eprj2`

一块真实的电化学工作站（EIS）板卡工程，由项目作者本人提供并授权在本仓库公开，仅作测试样例使用。

| 项 | 值 |
|---|---|
| 格式 | `.eprj2`（单文件数据库，旧版工程格式） |
| 体积 | 2,703,360 B |
| SHA-256 | `4C8E20AFEB2B1577F2A842049BCC8C98B184802D1B70AE95D744B603BDD4F4D1` |
| 结构 | 1 个 Board：1 个原理图（1 张图页）+ 1 个 PCB |

**实测能力（嘉立创EDA专业版 4.1.126，无头 CLI）**

| 操作 | 结果 |
|---|---|
| `open --path` 无头打开 | 成功，`path` 回显正确 |
| `dmt_Project.getCurrentProjectInfo()` | 返回完整文档树（Project → Board → Schematic/Page + 独立 PCB 条目） |
| `sch_ManufactureData.getNetlistFile(name,'Protel2')` | 成功，46,915 B / 3,332 行 |
| `sch_ManufactureData.getBomFile(name)` | 成功，8,572 B xlsx |
| `sch_Drc.check()` | 返回 `false` |

**为什么放一个旧格式工程**

1. 证明读取侧对 `.eprj2` / `.eprj3` 双格式通用——门禁快照的取数基于归一化文档树与生产资料导出，不依赖文本解析。
2. 提供一个**有真实器件与网络关系**的样本，避免所有测试都跑在空工程上（W1 的空网表只有 20 B）。
3. 反向记录一个边界：`.eprj2 → .eprj3` **没有可编程转换路径**（详见 `evidence/W2/W2-环境与格式验证.md`），CI 内不得承诺自动升级；本样例在门禁中始终只作 read-only 输入。

**使用注意**

- 这是二进制工程文件，请勿用文本编辑器修改；`.gitattributes` 已标记 `*.eprj2 binary`。
- 客户端弹出格式升级提示时，**不要**在本仓库副本上点升级，否则哈希变化会导致测试基线失效。需要 `.eprj3` 版本时另存到临时目录。
