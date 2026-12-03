"""CostLadder: checklist items climb a cost ladder (rules, light model, big model).

Numbers come from one JSON file, chosen in this order:
  1. the path in the VIDEO_RESULTS environment variable,
  2. video/data/results.json if it exists,
  3. video/data/results.fixture.json (watermarked "FIXTURE, not real results").

Render: manim -ql video/manim/cost_ladder.py CostLadder
Uses Text only (no LaTeX needed).
"""
import json
import os
from pathlib import Path

from manim import (
    DOWN, LEFT, RIGHT, UP, UL, UR, ORIGIN,
    Create, FadeIn, FadeOut, GrowFromCenter, Rectangle, RoundedRectangle,
    Scene, Text, Transform, VGroup, Write, config,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
BLUE = "#2a78d6"
ORANGE = "#eb6834"
BRAND = "#a94312"
PAPER = "#f4f3ee"
INK = "#26221f"
MUTED = "#675a53"
FONT = "Helvetica Neue"
config.media_dir = str(Path(__file__).resolve().parent.parent / "media")
STEPS = ("rules", "light", "big")
STEP_LABEL = {"rules": "Rules (free)", "light": "Light model", "big": "Big model"}
STEP_COLOR = {"rules": BLUE, "light": ORANGE, "big": BRAND}


def load_results():
    env = os.environ.get("VIDEO_RESULTS")
    path = Path(env) if env else DATA_DIR / "results.json"
    if not path.exists():
        path = DATA_DIR / "results.fixture.json"
    with open(path, encoding="utf-8") as fh:
        return json.load(fh), path


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def pct(v):
    return f"{v * 100:.1f}%" if is_num(v) else "n/a"


def usd(v):
    return f"${v:.4f}" if is_num(v) else "n/a"


def txt(s, size=28, color=INK, weight="NORMAL"):
    return Text(s, font=FONT, font_size=size, color=color, weight=weight)


class CostLadder(Scene):
    def construct(self):
        config.background_color = PAPER
        self.camera.background_color = PAPER
        data, path = load_results()

        if data.get("fixture"):
            mark = txt("FIXTURE, not real results", 64, "#c80000", "BOLD").rotate(0.3)
            mark.set_opacity(0.25)
            self.add_foreground_mobject(mark)

        title = txt("Most checks never need a model", 40, INK, "BOLD").to_edge(UP, buff=0.35)
        src = txt(f"run {data.get('run_id', 'n/a')}", 20, MUTED).next_to(title, DOWN, buff=0.12)
        self.play(Write(title), FadeIn(src), run_time=0.8)

        xs = {"rules": -4.3, "light": -0.3, "big": 3.7}
        tops = {"rules": -2.9, "light": -2.1, "big": -1.3}
        bottom = -3.8
        step_mobs = VGroup()
        for s in STEPS:
            h = tops[s] - bottom
            block = Rectangle(width=3.6, height=h, fill_color=STEP_COLOR[s], fill_opacity=0.9, stroke_width=0)
            block.move_to([xs[s], bottom + h / 2, 0])
            label = txt(STEP_LABEL[s], 24, "#ffffff", "BOLD").move_to(block)
            step_mobs.add(VGroup(block, label))
        self.play(*[GrowFromCenter(m) for m in step_mobs], run_time=0.8)

        cost_total = 0.0
        cost_known = True
        cost_label = txt("Model cost per site", 22, MUTED).to_corner(UR, buff=0.4).shift(DOWN * 0.9)
        cost_text = txt(usd(cost_total), 40, ORANGE, "BOLD").next_to(cost_label, DOWN, buff=0.1)
        self.play(FadeIn(cost_label), FadeIn(cost_text), run_time=0.4)

        stacks = {s: 0 for s in STEPS}
        ladder = data.get("ladder") or []
        for entry in ladder:
            stop = entry.get("stops_at", "rules")
            if stop not in STEPS:
                continue
            box = RoundedRectangle(corner_radius=0.08, width=3.2, height=0.42,
                                   fill_color="#ffffff", fill_opacity=1, stroke_color=INK, stroke_width=1.5)
            box_label = txt(entry.get("item", "?"), 20, INK)
            item = VGroup(box, box_label)
            item.move_to([xs["rules"], 2.2, 0])
            self.play(FadeIn(item, shift=DOWN * 0.3), run_time=0.25)

            def slot(step):
                return [xs[step], tops[step] + 0.25 + stacks[step] * 0.46, 0]

            path_steps = STEPS[: STEPS.index(stop) + 1]
            for i, step in enumerate(path_steps):
                if i > 0:
                    self.play(item.animate.move_to([xs[step], tops[step] + 1.6, 0]), run_time=0.35)
                self.play(item.animate.move_to(slot(step)), run_time=0.35)
            stacks[stop] += 1
            box.set_stroke(STEP_COLOR[stop], width=3)

            if stop != "rules":
                c = entry.get("cost_usd")
                if is_num(c):
                    cost_total += c
                else:
                    cost_known = False
                new = txt(usd(cost_total) if cost_known else "n/a", 40, ORANGE, "BOLD").move_to(cost_text)
                self.play(Transform(cost_text, new), run_time=0.4)

        counts = ", ".join(f"{STEP_LABEL[s]}: {stacks[s]}" for s in STEPS)
        summary = txt(counts, 24, INK).next_to(src, DOWN, buff=0.25)
        self.play(FadeIn(summary), run_time=0.5)
        self.wait(1.2)

        self.play(*[FadeOut(m) for m in self.mobjects if m not in self.foreground_mobjects], run_time=0.6)

        gate = data.get("gate") or {}
        rows = {r.get("variant"): r for r in data.get("variants") or []}
        base = rows.get(gate.get("baseline"), {})
        cand = rows.get(gate.get("candidate"), {})
        gtitle = txt("The gate", 44, INK, "BOLD").to_edge(UP, buff=0.5)
        self.play(Write(gtitle), run_time=0.5)

        def column(name, row, color):
            head = txt(f"{name}: {row.get('variant', 'n/a')}", 32, color, "BOLD")
            acc = txt(f"Accuracy {pct(row.get('item_accuracy'))}", 28)
            cost = txt(f"Cost per site {usd(row.get('cost_per_site_usd'))}", 28)
            return VGroup(head, acc, cost).arrange(DOWN, aligned_edge=LEFT, buff=0.25)

        left = column("Baseline", base, ORANGE).move_to([-3.4, 1.0, 0])
        right = column("Candidate", cand, BLUE).move_to([3.4, 1.0, 0])
        self.play(FadeIn(left, shift=RIGHT * 0.3), FadeIn(right, shift=LEFT * 0.3), run_time=0.8)

        reasons = gate.get("reasons") or []
        if reasons:
            rtext = VGroup(*[txt(r, 20, MUTED) for r in reasons[:3]]).arrange(DOWN, buff=0.12).move_to([0, -0.9, 0])
            self.play(FadeIn(rtext), run_time=0.5)

        ok = bool(gate.get("eligible"))
        color = BLUE if ok else ORANGE
        word = txt("ACCEPTED" if ok else "REJECTED", 72, color, "BOLD")
        frame_box = RoundedRectangle(corner_radius=0.15, width=word.width + 0.6, height=word.height + 0.5,
                                     stroke_color=color, stroke_width=8)
        stamp = VGroup(frame_box, word.move_to(frame_box)).rotate(-0.12).move_to([0, -2.5, 0])
        self.play(Create(frame_box), FadeIn(word, scale=1.6), run_time=0.6)
        self.wait(2)
