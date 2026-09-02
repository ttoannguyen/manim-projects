"""Visual Kit v0 — proof of concept.

A self-contained demonstration of the direction in ``docs/DIRECTION-FROM-PAM.md``:
a small THEME token set, a handful of pre-designed component builders, and named
motion presets, composed into one clean, 3Blue1Brown-style explainer frame.

This is deliberately standalone (not wired into the compiler yet) so the visual
quality of the kit can be judged before committing the approach.

Render:
    manim -qm scripts/visual_kit_demo.py KitDemo
"""

from __future__ import annotations

from manim import (
    BOLD,
    DOWN,
    LEFT,
    RIGHT,
    UP,
    CapStyleType,
    Create,
    FadeIn,
    Indicate,
    LaggedStart,
    Line,
    LineJointType,
    MathTex,
    Polygon,
    RoundedRectangle,
    Scene,
    Text,
    VGroup,
    Write,
)

# ---------------------------------------------------------------------------
# THEME — one place for palette, type scale and spacing (the "src/theme.ts").
# ---------------------------------------------------------------------------
THEME = {
    "bg": "#0E1A24",
    "ink": "#EAF2F4",
    "muted": "#7C93A0",
    "accent": "#00C46A",   # Xanh green   — leg a
    "accent2": "#39D0C6",  # teal         — leg b
    "warn": "#F4B942",     # amber        — hypotenuse c
    "font": "sans-serif",
    "h1": 52,
    "sub": 26,
    "body": 30,
}


# ---------------------------------------------------------------------------
# COMPONENTS — parameterised VGroup builders, each already visually resolved.
# ---------------------------------------------------------------------------
def title_card(title: str, subtitle: str | None = None) -> VGroup:
    """A heading with an accent rule and optional muted subtitle."""
    head = Text(title, font=THEME["font"], weight=BOLD,
                font_size=THEME["h1"], color=THEME["ink"])
    rule = Line(LEFT, RIGHT, color=THEME["accent"], stroke_width=5)
    rule.set_width(head.width).next_to(head, DOWN, buff=0.18, aligned_edge=LEFT)
    parts = [head, rule]
    if subtitle:
        sub = Text(subtitle, font=THEME["font"], font_size=THEME["sub"],
                   color=THEME["muted"])
        sub.next_to(rule, DOWN, buff=0.22, aligned_edge=LEFT)
        parts.append(sub)
    return VGroup(*parts)


def labeled_right_triangle(a: float, b: float,
                           labels=("a", "b", "c")) -> VGroup:
    """Right triangle with colour-coded sides and a right-angle marker.

    Colours are wired to THEME so a formula can reuse the same encoding.
    """
    p0 = [0.0, 0.0, 0.0]          # right angle
    p1 = [b, 0.0, 0.0]            # along +x  (leg b)
    p2 = [0.0, a, 0.0]            # along +y  (leg a)

    fill = Polygon(p0, p1, p2, color=THEME["ink"],
                   fill_color=THEME["ink"], fill_opacity=0.05, stroke_width=0)

    def edge(start, end, color):
        """A coloured side whose rounded ends blend cleanly into the corners."""
        line = Line(start, end, color=color, stroke_width=7)
        line.set_cap_style(CapStyleType.ROUND)
        return line

    leg_a = edge(p0, p2, THEME["accent"])
    leg_b = edge(p0, p1, THEME["accent2"])
    hyp_c = edge(p1, p2, THEME["warn"])

    m = 0.28
    square = Polygon([m, 0, 0], [m, m, 0], [0, m, 0], [0, 0, 0],
                     color=THEME["muted"], stroke_width=3)
    square.set_joint_type(LineJointType.MITER)

    la = Text(labels[0], font=THEME["font"], font_size=THEME["body"],
              color=THEME["accent"]).next_to(leg_a, LEFT, buff=0.2)
    lb = Text(labels[1], font=THEME["font"], font_size=THEME["body"],
              color=THEME["accent2"]).next_to(leg_b, DOWN, buff=0.2)
    lc = Text(labels[2], font=THEME["font"], font_size=THEME["body"],
              color=THEME["warn"]).move_to(hyp_c.get_center() + (UP + RIGHT) * 0.32)

    group = VGroup(fill, leg_a, leg_b, hyp_c, square, la, lb, lc)
    group.move_to([0, 0, 0])
    return group


def formula_reveal(color_map=None) -> MathTex:
    """a^2 + b^2 = c^2 with each squared term colour-matched to a side."""
    tex = MathTex("a^2", "+", "b^2", "=", "c^2", font_size=72)
    tex.set_color(THEME["ink"])
    if color_map:
        tex[0].set_color(color_map["a"])
        tex[2].set_color(color_map["b"])
        tex[4].set_color(color_map["c"])
    return tex


def card(content: VGroup, pad: float = 0.5) -> VGroup:
    """Wrap any component in a soft rounded panel for depth."""
    box = RoundedRectangle(
        corner_radius=0.18,
        width=content.width + 2 * pad,
        height=content.height + 2 * pad,
        stroke_color=THEME["muted"], stroke_width=1.5,
        fill_color="#12222E", fill_opacity=0.55,
    ).move_to(content.get_center())
    return VGroup(box, content)


# ---------------------------------------------------------------------------
# MOTION PRESETS — named, reusable animations (params, not keyframes).
# ---------------------------------------------------------------------------
def write_on(scene: Scene, mobject, run_time: float = 1.2) -> None:
    scene.play(Write(mobject, run_time=run_time))


def fade_cascade(scene: Scene, group: VGroup, lag: float = 0.15,
                 run_time: float = 1.4) -> None:
    scene.play(LaggedStart(
        *[FadeIn(m, shift=UP * 0.25) for m in group],
        lag_ratio=lag, run_time=run_time))


def draw_then_label(scene: Scene, strokes: VGroup, labels: VGroup) -> None:
    scene.play(Create(strokes, run_time=1.6))
    fade_cascade(scene, labels, lag=0.2, run_time=1.0)


def emphasize(scene: Scene, mobject, color=None) -> None:
    scene.play(Indicate(mobject, color=color or THEME["accent"], scale_factor=1.15))


# ---------------------------------------------------------------------------
# DEMO SCENE — the agent's job is to *compose* the above, never draw geometry.
# ---------------------------------------------------------------------------
class KitDemo(Scene):
    def construct(self):
        self.camera.background_color = THEME["bg"]

        title = title_card("Định lý Pythagoras",
                           "Trong tam giác vuông").to_corner(UP + LEFT, buff=0.7)

        tri = labeled_right_triangle(2.6, 3.4).scale(0.95)
        tri_panel = card(tri).to_edge(LEFT, buff=1.0).shift(DOWN * 0.8)

        color_map = {"a": THEME["accent"], "b": THEME["accent2"], "c": THEME["warn"]}
        formula = formula_reveal(color_map)
        formula.to_edge(RIGHT, buff=1.6).shift(DOWN * 0.6)

        caption = Text("Bình phương cạnh huyền bằng tổng bình phương hai cạnh góc vuông",
                       font=THEME["font"], font_size=22, color=THEME["muted"])
        caption.to_edge(DOWN, buff=0.5)

        # Composed timeline from motion presets only.
        write_on(self, title)
        strokes = VGroup(tri_panel[0], tri[0], tri[1], tri[2], tri[3], tri[4])
        labels = VGroup(tri[5], tri[6], tri[7])
        draw_then_label(self, strokes, labels)
        write_on(self, formula, run_time=1.4)
        emphasize(self, formula[4], color=THEME["warn"])
        fade_cascade(self, VGroup(caption), lag=0, run_time=0.8)
        self.wait(1.2)
