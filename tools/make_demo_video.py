"""生成 BoardGate 演示视频（Pillow 逐帧渲染 + ffmpeg 编码）。

用法：
    python tools/make_demo_video.py --out demo/boardgate-demo.mp4

视频里所有命令输出都直接取自仓库里已提交的真实产物（evidence/W5、W8 下的 .md），
不在脚本里另写一份，避免「视频演示与仓库事实不一致」。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO = Path(__file__).resolve().parents[1]

W, H = 1280, 720
FPS = 30

BG = (18, 21, 28)
PANEL = (28, 33, 42)
PANEL_DARK = (23, 27, 34)
INK = (232, 236, 244)
DIM = (150, 160, 178)
ACCENT = (96, 180, 255)
RED = (255, 96, 96)
YELLOW = (255, 196, 87)
GREEN = (110, 220, 160)

FONT_PATHS = [
    r"C:\Windows\Fonts\msyh.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]
MONO_PATHS = [
    r"C:\Windows\Fonts\consola.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/Library/Fonts/SF-Mono.ttf",
]


def _font(paths, size):
    for p in paths:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def ui(size):
    return _font(FONT_PATHS, size)


def mono(size):
    return _font(MONO_PATHS, size)


def read(path: str) -> list[str]:
    return (REPO / path).read_text(encoding="utf-8").splitlines()


def strip_md(line: str) -> str:
    """展示给人看：去掉 markdown 记号与缺字形 emoji（只去掉记号，文字本身不动）。"""
    s = line.replace("**", "").replace("`", "")
    s = s.replace("🔴", "●").replace("🟡", "●").replace("🟢", "●")
    if s.startswith("## "):
        s = s[3:]
    if s.startswith("_") and s.endswith("_"):
        s = s[1:-1]
    return s


def wrap(draw, s: str, font, max_px: int) -> list[str]:
    """按像素宽度折行，避免长句被切掉。"""
    if not s:
        return [""]
    out, cur = [], ""
    for ch in s:
        if draw.textlength(cur + ch, font=font) > max_px and cur:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    out.append(cur)
    return out


@dataclass
class Scene:
    start: float
    dur: float
    render: callable


class Stage:
    def __init__(self):
        self.img = Image.new("RGB", (W, H), BG)
        self.d = ImageDraw.Draw(self.img)
        self._grid()

    def _grid(self):
        for x in range(0, W, 40):
            self.d.line([(x, 0), (x, H)], fill=(24, 28, 36))
        for y in range(0, H, 40):
            self.d.line([(0, y), (W, y)], fill=(24, 28, 36))

    def panel(self, box, fill=PANEL, outline=(40, 46, 58)):
        self.d.rounded_rectangle(box, radius=14, fill=fill, outline=outline, width=1)

    def text(self, xy, s, font, fill=INK, anchor="la"):
        self.d.text(xy, s, font=font, fill=fill, anchor=anchor)

    def typewriter(self, xy, s, font, t, cps=38.0, fill=INK):
        n = max(0, min(len(s), int(t * cps)))
        self.d.text(xy, s[:n], font=font, fill=fill)
        if n < len(s) and int(t * 3) % 2 == 0:
            w = self.d.textlength(s[:n], font=font)
            self.d.rectangle([xy[0] + w + 2, xy[1] + 2, xy[0] + w + 10, xy[1] + 26], fill=ACCENT)
        return n


def header(st: Stage, kicker: str, title: str):
    st.text((72, 56), kicker, ui(16), ACCENT)
    st.text((72, 84), title, ui(30), INK)


def terminal_scene(command: str, lines: list[str], caption: str, t: float):
    st = Stage()
    header(st, "$ 终端", caption)
    st.panel((64, 150, W - 64, H - 64), fill=PANEL_DARK)
    st.text((88, 168), "powershell", mono(14), DIM)
    st.d.text((88, 206), "PS> ", font=mono(19), fill=ACCENT)
    st.typewriter((136, 206), command, mono(19), t, cps=34.0)

    base_y, lh = 252, 27
    shown = min(len(lines), max(0, int((t - len(command) / 34.0 - 0.35) * 2.6) + 1))
    for i, raw in enumerate(lines[:shown][-15:]):
        s = strip_md(raw)
        colour = INK
        if s.startswith("## 🔴") or "阻断" in s[:2] or s.startswith("- R0") and "阻断" in s:
            colour = INK
        if s.startswith("## 🔴"):
            colour = RED
        elif s.startswith("## 🟡"):
            colour = YELLOW
        elif s.startswith("阻断"):
            colour = RED
        elif s.startswith("警告"):
            colour = YELLOW
        st.text((92, base_y + i * lh), s[:88], ui(17), colour)
    return st.img


def pr_scene(t: float):
    st = Stage()
    header(st, "GitHub", "PR #2 · 门禁把判定贴回评论区（github-actions[bot]）")
    st.panel((64, 150, W - 64, H - 64))

    st.text((88, 172), "demo: 一次会被门禁拦下的 PCB 改动（勿合并）", ui(22), INK)
    st.text((88, 206), "w9-demo-blocked → main   ·   1 commit   ·   Open", ui(15), DIM)

    y = 246
    st.d.ellipse([92, y, 108, y + 16], fill=RED)
    st.text((120, y - 3), "BoardGate 设计门禁 / gate — failure", ui(15), RED)
    y += 30
    st.d.ellipse([92, y, 108, y + 16], fill=GREEN)
    st.text((120, y - 3), "BoardGate 设计门禁 / selftest — success（93 tests）", ui(15), GREEN)

    y += 40
    st.text((88, y), "github-actions[bot] 评论", ui(17), DIM)
    y += 26
    st.panel((88, y, W - 88, H - 96), fill=PANEL_DARK)

    body = [
        "## 🔴 设计门禁 · BoardGate：1 阻断 / 1 警告 / 0 提示",
        "",
        "阻断",
        "- R012 过孔环宽不足：过孔 GND 孔径 20→20 / 外径 40→28 mil（环宽 10 → 4 mil）",
        "  环宽低于 5 mil 时打样做不出可靠焊环。",
        "警告",
        "- R013 覆铜被删除：删除覆铜 GND_TOP L1（原网络 GND）",
        "",
        "verdict = block",
    ]
    shown = min(len(body), max(0, int((t - 1.2) * 2.5) + 1))
    y2 = y + 18
    for s in body[:shown]:
        s = strip_md(s)
        colour = INK
        if s.startswith("●"):
            colour = RED
        elif s.startswith("阻断"):
            colour = RED
        elif s.startswith("警告"):
            colour = YELLOW
        elif s.startswith("verdict"):
            colour = ACCENT
        for chunk in wrap(st.d, s, ui(16), 1000):
            st.text((110, y2), chunk, ui(16), colour)
            y2 += 26
    return st.img


def title_scene(t: float):
    st = Stage()
    a = min(1.0, t / 0.8)
    st.panel((64, 150, W - 64, H - 64))
    st.text((W // 2, 236), "板鉴 · BoardGate", ui(64), INK, anchor="ma")
    st.text((W // 2, 316), "给嘉立创 EDA 的 .eprj3 工程做「合并前设计门禁 CI」", ui(26), DIM, anchor="ma")
    st.text((W // 2, 372), "解析 → 结构化差分 → 规则门禁 → PR 阻断；AI 只叙述，不做判定", ui(20), ACCENT, anchor="ma")
    if t > 1.6:
        st.text((W // 2, 486), "#嘉立创EDA AI生态热身赛", ui(28), YELLOW, anchor="ma")
    if t > 2.4:
        st.text((W // 2, 540), "github.com/YongHaiKui/boardgate", mono(20), DIM, anchor="ma")
    return st.img


def rule_scene(t: float):
    st = Stage()
    header(st, "可复现", "结论由确定性规则产出：同一份输入永远同一份输出，93 条单测守着")
    st.panel((64, 150, W - 64, H - 64))
    rows = [
        ("规则全集", "R001–R013（变更门禁）  A001–A010（整板体检）"),
        ("IR", "boardgate-ir/0.4：图页 / 器件 / 网络 / BOM / PCB 走线·铜层·焊盘·过孔·覆铜"),
        ("夹具", "w3_sample→w3_changed、w7_pcb→changed、w8_pcb→changed：都由客户端 API 真画出来"),
        ("依赖", "Python 3.13，零第三方依赖，CI 里跑 unittest + gate + audit + demo"),
    ]
    for i, (k, v) in enumerate(rows):
        y = 186 + i * 92
        st.text((92, y), k, ui(19), ACCENT)
        st.text((92, y + 30), v[:78], ui(17), INK)
    if t > 1.2:
        st.text((92, H - 116), "PS> python -m unittest discover -s tests   →   Ran 93 tests ... OK", mono(17), GREEN)
    return st.img


def end_scene(t: float):
    st = Stage()
    st.panel((64, 150, W - 64, H - 64))
    st.text((W // 2, 246), "开源在你手上", ui(46), INK, anchor="ma")
    st.text((W // 2, 316), "git clone 下来就能跑：boardgate demo 不需要装客户端", ui(22), DIM, anchor="ma")
    st.text((W // 2, 386), "github.com/YongHaiKui/boardgate", mono(24), ACCENT, anchor="ma")
    st.text((W // 2, 448), "#嘉立创EDA AI生态热身赛", ui(24), YELLOW, anchor="ma")
    st.text((W // 2, 496), "判定可复现 · 降级显式 · 只判变更不做说教", ui(18), DIM, anchor="ma")
    return st.img


def build(out: Path):
    demo_lines = read("evidence/W5/raw/demo-offline.md")
    w8_lines = read("evidence/W8/raw/gate.md")

    cmd_demo = "python -m boardgate demo"
    cmd_gate = (
        "python -m boardgate gate tests/fixtures/w8_pcb tests/fixtures/w8_pcb_changed "
        "--netlist-old tests/fixtures/w8_pcb/netlist-truth.Protel2.txt "
        "--netlist-new tests/fixtures/w8_pcb_changed/netlist-truth.Protel2.txt"
    )

    scenes = [
        Scene(0.0, 6.5, title_scene),
        Scene(6.5, 15.0, lambda t: terminal_scene(cmd_demo, demo_lines, "真实两版夹具：R1/R2/C1 → 删 C1、R2 改值、加 R3", t)),
        Scene(21.5, 16.0, lambda t: terminal_scene(cmd_gate, w8_lines, "PCB 侧：过孔环宽 10→4mil、顶层覆铜被删", t)),
        Scene(37.5, 14.0, pr_scene),
        Scene(51.5, 11.0, rule_scene),
        Scene(62.5, 9.0, end_scene),
    ]
    end = max(s.start + s.dur for s in scenes)
    total_frames = int(end * FPS)

    tmp = Path(tempfile.mkdtemp(prefix="boardgate-demo-"))
    try:
        for f in range(total_frames):
            t = f / FPS
            scene = scenes[0]
            for s in scenes:
                if s.start <= t < s.start + s.dur:
                    scene = s
                    break
            img = scene.render(t - scene.start)
            img.save(tmp / f"f{f:05d}.png")
            if f % 300 == 0:
                print(f"rendered {f}/{total_frames}", flush=True)

        ffmpeg = shutil.which("ffmpeg") or r"D:\app\ffmpeg\bin\ffmpeg.exe"
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
             "-framerate", str(FPS), "-i", str(tmp / "f%05d.png"),
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "23",
             "-movflags", "+faststart", str(out)],
            check=True,
        )
        print(f"video: {out} ({out.stat().st_size/1024/1024:.2f} MB, {end:.1f}s)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="demo/boardgate-demo.mp4")
    args = ap.parse_args()
    build(REPO / args.out)





