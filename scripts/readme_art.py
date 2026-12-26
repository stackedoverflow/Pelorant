"""Draws the README's pictures from recorded runs, so no figure in them is typed by hand.

    uv run --no-project --with fonttools==4.61.1 --with brotli --with uharfbuzz python scripts/readme_art.py

Each picture comes in light and dark, and in a wide and a narrow layout. Words are drawn as shapes in
Archivo, the app's own font, because a picture on GitHub can't load a font file.
"""

import io
import json
import math
from collections.abc import Callable
from functools import cache
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "readme"
RUN = ROOT / "evals" / "runs" / "hr-dev-luna" / "answers.jsonl"
GATE = ROOT / "evals" / "runs" / "gate-validation" / "full.json"
# 95% intervals and the bars set before the run (docs/evaluations/hr-dev-luna-results.md).
MEASURES = {"answer": (84.9, 96.0, 75.0), "decline": (76.0, 90.7, 80.0)}

Theme = dict[str, str]
# SPEC 5.2.
LIGHT: Theme = {
    "ink": "#162226", "ink-2": "#44555b", "ink-3": "#5a6a70", "line": "#c3cdd0",
    "live": "#2a66b8", "third": "#8a3f7d", "fail": "#a62b2b",
}  # fmt: skip
DARK: Theme = {
    "ink": "#e8eeef", "ink-2": "#b4c1c5", "ink-3": "#93a2a7", "line": "#3a474c",
    "live": "#5b93dc", "third": "#b565a6", "fail": "#f0857d",
}  # fmt: skip


@cache
def face(weight: int, width: int) -> hb.Font:
    font = TTFont(ROOT / "web" / "public" / "fonts" / "archivo-latin.woff2")
    font.flavor = None
    plain = io.BytesIO()
    font.save(plain)
    made = hb.Font(hb.Face(plain.getvalue()))
    made.set_variations({"wght": weight, "wdth": width})
    return made


class Picture:
    def __init__(self, width: int, height: int, theme: Theme) -> None:
        self.width, self.height, self.theme = width, height, theme
        self.parts: list[str] = []

    def text(
        self, x: float, y: float, words: str, size: float, colour: str = "ink", *,
        weight: int = 500, width: int = 100, anchor: str = "start",
    ) -> float:  # fmt: skip
        """Draws `words` with their baseline at `y`, and returns how wide they are."""
        font = face(weight, width)
        buffer = hb.Buffer()
        buffer.add_str(words)
        buffer.guess_segment_properties()
        hb.shape(font, buffer, {"tnum": True})
        scale = size / font.face.upem
        total = sum(p.x_advance for p in buffer.glyph_positions) * scale
        at = x - {"start": 0.0, "middle": total / 2, "end": total}[anchor]
        shapes: list[str] = []
        for info, place in zip(buffer.glyph_infos, buffer.glyph_positions, strict=True):
            left, base = at + place.x_offset * scale, y - place.y_offset * scale

            def point(px: float, py: float, left: float = left, base: float = base) -> str:
                return f"{left + px * scale:.1f} {base - py * scale:.1f}"

            draw = hb.DrawFuncs()
            draw.set_move_to_func(lambda px, py, _, p=point: shapes.append("M" + p(px, py)))
            draw.set_line_to_func(lambda px, py, _, p=point: shapes.append("L" + p(px, py)))
            draw.set_quadratic_to_func(
                lambda ax, ay, px, py, _, p=point: shapes.append(f"Q{p(ax, ay)} {p(px, py)}")
            )
            draw.set_cubic_to_func(
                lambda ax, ay, bx, by, px, py, _, p=point: shapes.append(
                    f"C{p(ax, ay)} {p(bx, by)} {p(px, py)}"
                )
            )
            draw.set_close_path_func(lambda _: shapes.append("Z"))
            font.draw_glyph(info.codepoint, draw, None)
            at += place.x_advance * scale
        self.parts.append(f'<path fill="{self.theme[colour]}" d="{"".join(shapes)}"/>')
        return total

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        colour: str = "ink",
        width: float = 2,
        dash: str = "",
    ) -> None:
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<path d="M{x1:.2f} {y1:.2f}L{x2:.2f} {y2:.2f}" stroke="{self.theme[colour]}" '
            f'stroke-width="{width}"{extra}/>'
        )

    def ring(self, x: float, y: float, r: float, colour: str = "ink", width: float = 2) -> None:
        self.parts.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r}" stroke="{self.theme[colour]}" stroke-width="{width}" fill="none"/>'
        )

    def disc(self, x: float, y: float, r: float, colour: str = "ink") -> None:
        self.parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r}" fill="{self.theme[colour]}"/>')

    def curve(self, points: list[tuple[float, float]], colour: str, width: float, dash: str = "") -> None:
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in points)
        self.parts.append(
            f'<path d="{d}" stroke="{self.theme[colour]}" stroke-width="{width}" fill="none" '
            f'stroke-linejoin="round" stroke-linecap="round"{extra}/>'
        )

    def save(self, name: str) -> None:
        (OUT / name).write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
            f'width="{self.width}" height="{self.height}" fill="none">' + "".join(self.parts) + "</svg>\n",
            encoding="utf-8",
        )


# ---- the recorded results


def answers() -> tuple[list[bool], list[bool]]:
    """Whether each question was handled right: those the documents answer, then those they don't."""
    rows = [json.loads(line) for line in RUN.read_text(encoding="utf-8").splitlines()]
    decline = {"unanswerable", "access_restricted"}
    return (
        [r["verdict"] == "right" for r in rows if r["type"] not in decline],
        [r["verdict"] == "right" for r in rows if r["type"] in decline],
    )


def approvals() -> tuple[list[int], list[float], list[float]]:
    """For two identical releases: questions seen, and how often each test wrongly approves one."""
    rows = [
        r for r in json.loads(GATE.read_text())["summary"]["rows"] if r["scenario"] == "identical_improve"
    ]
    return (
        [r["max_units"] for r in rows],
        [100 * r["promote"]["rate"] for r in rows],
        [100 * r["control_promote"]["rate"] for r in rows],
    )


# ---- pictures


def dial(p: Picture, cx: float, cy: float, r: float) -> None:
    """A bearing ring with one mark for each question. Right ones are blue; wrong ones stand outside it."""
    to_answer, to_decline = answers()

    def mark(degrees: float, inner: float, outer: float, colour: str, width: float) -> None:
        a = math.radians(degrees - 90)
        p.line(
            cx + inner * math.cos(a), cy + inner * math.sin(a),
            cx + outer * math.cos(a), cy + outer * math.sin(a), colour, width,
        )  # fmt: skip

    gap = 7.0
    step = (360 - 2 * gap) / (len(to_answer) + len(to_decline))
    at = gap / 2 + step / 2
    for group in (to_answer, to_decline):
        for right in group:
            if right:
                mark(at, r * 0.86, r, "live", r * 0.0125)
            else:
                mark(at, r * 1.03, r * 1.15, "fail", r * 0.02)
            at += step
        at += gap
    p.ring(cx, cy, r * 0.8, "line", 1.5)
    for tick in range(72):
        long = tick % 6 == 0
        mark(tick * 5, r * (0.73 if long else 0.765), r * 0.8, "ink-3", 1.5)
    # The sight: it points at the two places where one kind of question ends and the other begins.
    boundary = gap + len(to_answer) * step
    for degrees in (0.0, boundary):
        mark(degrees, r * 0.62, r * 1.15, "ink", 2.5)
    right, total = sum(to_answer) + sum(to_decline), len(to_answer) + len(to_decline)
    p.text(cx, cy + r * 0.13, str(right), r * 0.5, weight=700, width=112, anchor="middle")
    p.text(cx, cy + r * 0.32, f"of {total} right", r * 0.125, "ink-2", anchor="middle")


def hero(theme: Theme, narrow: bool) -> Picture:
    if narrow:
        p = Picture(640, 900, theme)
        p.text(36, 118, "Pelorant", 104, weight=800, width=125)
        p.text(40, 184, "Know whether your", 38, "ink-2")
        p.text(40, 232, "answers are right.", 38, "ink-2")
        dial(p, 320, 580, 246)
        return p
    p = Picture(1280, 520, theme)
    p.text(0, 262, "Pelorant", 122, weight=800, width=125)
    p.text(5, 326, "Know whether your answers are right.", 33, "ink-2")
    dial(p, 1020, 260, 216)
    return p


def intervals(theme: Theme, narrow: bool) -> Picture:
    """Both main measures on one scale, each with the bar its lower end had to clear."""
    to_answer, to_decline = answers()
    rows = [
        ("Answers right", "when the documents have the answer", to_answer, MEASURES["answer"]),
        ("Declines", "when they don't", to_decline, MEASURES["decline"]),
    ]
    if narrow:
        p, left, right, top, gap = Picture(640, 540, theme), 24.0, 616.0, 124.0, 224.0
    else:
        p, left, right, top, gap = Picture(1280, 330, theme), 430.0, 1050.0, 74.0, 122.0
    low, high = 70.0, 100.0

    def x(value: float) -> float:
        return left + (value - low) / (high - low) * (right - left)

    foot = top + gap + (84 if narrow else 78)
    for value in range(70, 101, 10):
        p.line(x(value), foot, x(value), foot + 8, "ink-3", 1.5)
        side = "start" if narrow and value == 70 else "end" if narrow and value == 100 else "middle"
        p.text(x(value), foot + 36, f"{value}%", 20, "ink-3", anchor=side)
    p.line(left, foot, right, foot, "ink-3", 1.5)
    for index, (name, when, marks, (start, end, bar)) in enumerate(rows):
        y, share = top + index * gap, 100 * sum(marks) / len(marks)
        if narrow:
            p.text(24, y - 76, name, 32, weight=650)
            p.text(24, y - 46, when, 23, "ink-2")
        else:
            p.text(0, y - 3, name, 30, weight=650)
            p.text(0, y + 27, when, 21, "ink-2")
        p.line(x(bar), y - 26, x(bar), y + 26, "ink", 2, "5 4")
        p.line(x(start), y, x(end), y, "live", 4)
        for tip in (start, end):
            p.line(x(tip), y - 9, x(tip), y + 9, "live", 4)
        p.disc(x(share), y, 11, "live")
        figures, x0 = f"{share:.1f}%", 616.0 if narrow else 1280.0
        if narrow:
            p.text(x0, y - 62, figures, 44, weight=700, width=108, anchor="end")
        else:
            p.text(x0, y + 1, figures, 38, weight=700, width=108, anchor="end")
            p.text(x0, y + 29, f"{sum(marks)} of {len(marks)}", 20, "ink-2", anchor="end")
        cleared = start >= bar
        said = f"Its lower end had to reach {bar:.0f}%. " + ("It did." if cleared else "It didn't.")
        p.text(
            left if not narrow else 24, y + 50, said, 20 if not narrow else 23, "ink-2" if cleared else "fail"
        )
    return p


def looks(theme: Theme, narrow: bool) -> Picture:
    """How often each test wrongly approves one of two identical releases, as questions come in."""
    seen, ours, usual = approvals()
    if narrow:
        p, left, right, top, foot = Picture(640, 570, theme), 24.0, 616.0, 96.0, 480.0
    else:
        p, left, right, top, foot = Picture(1280, 490, theme), 60.0, 850.0, 40.0, 400.0
    ceiling = 24.0

    def at(count: int, share: float) -> tuple[float, float]:
        across = math.log(count / seen[0]) / math.log(seen[-1] / seen[0])
        return left + across * (right - left), foot - share / ceiling * (foot - top)

    for level in (0, 10, 20):
        y = at(seen[0], level)[1]
        p.line(left, y, right, y, "ink-3" if level == 0 else "line", 1.5)
        if not narrow:
            p.text(left - 12, y + 7, f"{level}%", 20, "ink-3", anchor="end")
        elif level:
            p.text(left, y - 8, f"{level}%", 20, "ink-3")
    for index, count in enumerate(seen):
        x = at(count, 0)[0]
        p.line(x, foot, x, foot + 7, "ink-3", 1.5)
        side = "start" if index == 0 else "end" if index == len(seen) - 1 else "middle"
        if not narrow or index in (0, 1, 2, 3, 5):
            p.text(x, foot + 34, f"{count:,}", 20, "ink-3", anchor=side)
    p.text(left, foot + 66, "questions seen, at most", 20, "ink-3")
    p.curve([at(c, s) for c, s in zip(seen, usual, strict=True)], "third", 4, "2 9")
    p.curve([at(c, s) for c, s in zip(seen, ours, strict=True)], "ink", 4.5)
    for shares, colour in ((usual, "third"), (ours, "ink")):
        for count, share in zip(seen, shares, strict=True):
            p.disc(*at(count, share), 6, colour)
    (_, high), (_, low) = at(seen[-1], usual[-1]), at(seen[-1], ours[-1])
    if narrow:
        wide = p.text(24, 40, f"{usual[-1]:.1f}%", 38, "third", weight=700, width=108)
        p.text(24 + wide + 14, 38, "an ordinary test, checked as it runs", 23, "ink-2")
        p.text(616, low - 22, f"{ours[-1]:.1f}%  Pelorant's gate", 27, weight=700, anchor="end")
    else:
        for y, share, colour, first, second in (
            (high, usual[-1], "third", "An ordinary test,", "checked as it runs"),
            (low - 22, ours[-1], "ink", "Pelorant's gate,", "checked just as often"),
        ):
            p.text(884, y + 20, f"{share:.1f}%", 50, colour, weight=700, width=108)
            p.text(1066, y - 1, first, 21, "ink-2")
            p.text(1066, y + 24, second, 21, "ink-2")
    return p


# The steps of one question. Access is checked after those in CHECKED (STATUS.md, "Gateway core").
STOPS = (
    ("Question", "who is asking?"),
    ("Search", "by meaning and by words"),
    ("Rerank", "the best passages first"),
    ("Enough?", "if not, it declines"),
    ("Answer", "names its sources"),
    ("Record", "every step, kept"),
)
CHECKED = (0, 1, 3, 4)


def path(theme: Theme, narrow: bool) -> Picture:
    """The way of one question. A bar across the line is a check of access."""
    if narrow:
        p = Picture(640, 700, theme)
        p.line(50, 40, 50, 40 + 104 * (len(STOPS) - 1), "ink", 3)
        for index, (name, words) in enumerate(STOPS):
            y = 40 + 104 * index
            p.disc(50, y, 11, "ink")
            p.text(100, y + 4, name, 32, weight=650)
            p.text(100, y + 36, words, 23, "ink-2")
            if index in CHECKED:
                p.line(28, y + 60, 72, y + 60, "ink", 6)
        p.line(28, 668, 72, 668, "ink", 6)
        p.text(100, 676, "checks what this person may read", 23, "ink-2")
        return p
    p = Picture(1280, 230, theme)
    step = 226
    p.line(11, 60, 11 + step * (len(STOPS) - 1), 60, "ink", 3)
    for index, (name, words) in enumerate(STOPS):
        x = 11 + step * index
        p.disc(x, 60, 11, "ink")
        p.text(x - 11, 116, name, 28, weight=650)
        p.text(x - 11, 145, words, 18, "ink-2")
        if index in CHECKED:
            p.line(x + 130, 38, x + 130, 82, "ink", 6)
    p.line(3, 192, 3, 220, "ink", 6)
    p.text(20, 213, "checks again what this person may read", 20, "ink-2")
    return p


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    pictures: dict[str, Callable[[Theme, bool], Picture]] = {
        "hero": hero, "intervals": intervals, "looks": looks, "path": path,
    }  # fmt: skip
    for name, draw in pictures.items():
        for shade, theme in (("light", LIGHT), ("dark", DARK)):
            draw(theme, False).save(f"{name}-{shade}.svg")
            draw(theme, True).save(f"{name}-narrow-{shade}.svg")


if __name__ == "__main__":
    main()
