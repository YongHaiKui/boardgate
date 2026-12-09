# W9：PR 评论闭环 + 演示视频

W6 遗留的两项硬材料（提交要求里写着「演示视频」「PR 里能看到判定」）在本周补齐。

## 一、门禁真的会回帖

### 改了什么

`.github/workflows/boardgate.yml` 的 `gate` job：

- 加 `permissions: pull-requests: write`（不然 `gh` 没有写评论的权限）；
- 判定的退出码先落到 `steps.gate.outputs.exit_code`，**不在跑门禁那一步就退出**，
  这样后面的回帖步骤总能执行；
- 新增「把判定贴到 PR 评论」步骤：`gh pr comment --body-file --edit-last --create-if-none`，
  正文带 `<!-- boardgate:gate -->` 标记，重复运行编辑同一条评论而不是刷屏；
- 最后一步按结论 `exit 1`，让 PR 检查变红（判定与检查状态要一致，不能「红着脸说通过」）；
- OLD 侧网表写相对路径时自动挂 `/tmp/base` 前缀（baseline 在 base 分支的 archive 里）。

### 仓库变量

| 变量 | 值 |
|---|---|
| `BOARDGATE_PROJECT` | `projects/sample_board` |
| `BOARDGATE_NETLIST_OLD` | `projects/sample_board/netlist-truth.Protel2.txt` |
| `BOARDGATE_NETLIST_NEW` | `projects/sample_board/netlist-truth.Protel2.txt` |

`projects/sample_board` 是 W9 新入库的样例工程（内容与 `tests/fixtures/w8_pcb` 同源，都是客户端落盘），
它**不被单测引用**——第一次演示时把夹具本身改坏，导致 `selftest` 红了、`gate` 被 skip，才改成
「夹具归测试、样例工程归演示」两套。

### 实测（PR #3）

- PR：https://github.com/YongHaiKui/boardgate/pull/3 （`w9-demo-blocked` → `main`，不要合并）
- 运行：https://github.com/YongHaiKui/boardgate/actions/runs/48209497350
- `selftest`：**success**（93 tests + 四段离线门禁）
- `selftest` 九个步骤全 success（93 tests + 整板体检 + BOM + PCB 线宽 + 焊盘/过孔/覆铜 + demo）
- `gate`：**failure**（预期），其中「跑门禁」success、「把判定贴到 PR 评论」success、
  「按门禁结论设置退出码」failure —— 顺序与设计一致
- PR 评论：由 `github-actions[bot]` 发出，正文见 `raw/pr-comment.md`：

```
<!-- boardgate:gate -->
## 🔴 设计门禁 · BoardGate：1 阻断 / 1 警告 / 0 提示

**阻断**
- `R012` 过孔环宽不足：过孔 GND 孔径 20→20 / 外径 40→28 mil（环宽 10 → 4 mil）

**警告**
- `R013` 覆铜被删除：删除覆铜 GND_TOP L1（原网络 GND）

verdict = `block`
```

这次 PR 只动了 PCB 侧（原理图一字未改），所以命中的全是 PCB 规则——正好证明「原理图看不出来的
问题，门禁照样能拦」。

## 二、演示视频

`demo/boardgate-demo.mp4`：1280×720 / 30fps / 71.5 秒 / 0.5 MB，四段：

1. 片头：项目名、`.eprj3` 门禁定位、话题标签；
2. `boardgate demo` 跑真实两版夹具 → 2 阻断 / 1 警告（R001/R002/R003）；
3. PCB 两版门禁 → R012 阻断 + R013 警告；
4. PR #3 的评论区（bot 回帖 + `gate` 红、`selftest` 绿）；
5. 规则与单测：R001–R013 / A001–A010、IR 0.4、夹具来源、`93 tests OK`；
6. 片尾仓库地址与话题标签。

生成方式（可重出）：`python tools/make_demo_video.py --out demo/boardgate-demo.mp4`。
Pillow 逐帧渲染 + ffmpeg（`libx264 / yuv420p / crf 23 / +faststart`）编码，本机 ffmpeg 9.1
装在 `D:\app\ffmpeg\bin\ffmpeg.exe`（脚本里 `shutil.which` 找不到时会回退到这个路径）。

视频里出现的每条命令输出都直接 `read()` 自 `evidence/W5/raw/demo-offline.md` 与
`evidence/W8/raw/gate.md`，脚本不另存一份文案——避免「视频说的和仓库事实不一致」。

## 五个坑

| 编号 | 坑 |
|---|---|
| C28 | 用改坏 `tests/fixtures` 的方式演示，会让 `selftest` 直接红、`gate` 被 `needs` 跳过。演示目标必须是「测试不引用的目录」 |
| C29 | Pillow 用等宽字体（Consolas）画中文会全变豆腐块；混排文字必须用 CJK 字体（msyh），等宽只留给纯 ASCII 命令行 |
| C30 | 演示分支必须从 `origin/main` 干净重建。曾直接用 `git commit --amend` 改 message，把工作区里残留的「删掉整个 `projects/sample_board`、改坏 `tests/fixtures/w8_pcb`」一起带上，PR 一跑就 6 个用例红、`gate` 被 skip、评论发不出 |
| C31 | 演示改动曾意外进过 `main`（样例工程自己变成不合格板，PR 没有可演示的 diff）。已用 `bd4daa3` 把那一个文件还原到 `0d52ddb` 版本；`git log` 里留痕，不 rewrite 历史 |
| C32 | 已关闭的 PR 不能靠 `PATCH state=open` 复活（头分支被 force-push 过会 422）。重新演示只能开新 PR |

## 遗留

- 评论里暂未附「变更事件明细表」（只有 finding）；等有真实工程数据后再决定是否加。
- 视频是无声字幕版；若评审要求配音，需要额外的 TTS 环节。
- 历史 PR #1、#2 与 #3 的早期运行（`48206368644` / `48207176222` / `48209090325`）都保留着，可作「分支卫生」的反面教材对照。


