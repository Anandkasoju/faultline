"""Draw the README pictures in light and dark. Run: python docs/images/make.py"""

from html import escape
from pathlib import Path

FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Inter,Helvetica,Arial,sans-serif"
THEMES = {
    "light": dict(bg="#ffffff", ink="#191919", soft="#666666", line="#c2c2c2", accent="#257de0",
                  tint="#e9f2fd", mute="#b0b0b0", hidden="#f1f1f1"),
    "dark": dict(bg="#191919", ink="#efefef", soft="#9c9c9c", line="#474747", accent="#338ced",
                 tint="#17304d", mute="#666666", hidden="#262626"),
}  # fmt: skip

# Precision from the replay in docs/technical.md. Update both together.
RESULTS = [
    ("Faultline's trained model", 12.6),
    ("Biggest sudden rise", 9.0),
    ("Most complaints", 7.9),
    ("Random picks", 5.8),
]


def text(x, y, words, color, size=21, weight=400, anchor="start"):
    return (
        f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}">{escape(words)}</text>'
    )


def story(t):
    steps = [
        ("18 Feb 2022", "Three owners report a new pickup losing power",
         "“The vehicle would not exceed 25 MPH.”", False),
        ("28 Feb 2022", "Faultline puts it in that week's top 10",
         "It had only those three complaints to go on.", True),
        ("6 Oct 2022", "The maker recalls it for loss of drive power",
         "56,148 vehicles, 220 days after the alert.", False),
    ]  # fmt: skip
    out = [text(32, 48, "One real example: the 2022 Hyundai Santa Cruz", t["ink"], 25, 700)]
    out.append(f'<path d="M206 104V328" stroke="{t["line"]}" stroke-width="3"/>')
    for i, (day, head, note, ours) in enumerate(steps):
        y = 104 + i * 112
        if ours:
            out.append(
                f'<rect x="232" y="{y - 36}" width="544" height="84" rx="10" fill="{t["tint"]}"/>'
            )
        fill = t["accent"] if ours else t["mute"]
        out.append(
            f'<circle cx="206" cy="{y}" r="11" fill="{fill}" stroke="{t["bg"]}" stroke-width="4"/>'
        )
        out.append(text(180, y + 7, day, t["ink"], 21, 600, "end"))
        out.append(text(248, y - 2, head, t["ink"], 21, 600))
        out.append(text(248, y + 28, note, t["soft"], 20))
    return 392, out


def results(t):
    out = [
        text(32, 48, "How often an alert was followed by a recall", t["ink"], 25, 700),
        text(32, 80, "1,040 alerts from 2021 and 2022, each checked for one year", t["soft"], 20),
    ]
    left, scale = 312, 30
    for i, (name, value) in enumerate(RESULTS):
        y, w = 108 + i * 56, value * scale
        ours = i == 0
        out.append(text(296, y + 24, name, t["ink"], 20, 700 if ours else 400, "end"))
        out.append(
            f'<path d="M{left} {y}h{w - 4:.0f}a4 4 0 0 1 4 4v26a4 4 0 0 1-4 4h-{w - 4:.0f}z" '
            f'fill="{t["accent"] if ours else t["mute"]}"/>'
        )
        out.append(text(left + w + 12, y + 25, f"{value}%", t["ink"], 20, 700 if ours else 400))
    out.append(f'<path d="M{left} 98V322" stroke="{t["line"]}" stroke-width="2"/>')
    return 344, out


def rewind(t):
    out = [
        text(32, 48, "Testing it by rewinding time", t["ink"], 25, 700),
        f'<rect x="32" y="116" width="352" height="112" rx="10" fill="{t["tint"]}"/>',
        f'<rect x="416" y="116" width="352" height="112" rx="10" fill="{t["hidden"]}" '
        f'stroke="{t["mute"]}" stroke-width="2" stroke-dasharray="8 6"/>',
        text(208, 164, "The past", t["ink"], 23, 700, "middle"),
        text(208, 198, "Faultline reads only this", t["ink"], 20, 400, "middle"),
        text(592, 164, "The future", t["ink"], 23, 700, "middle"),
        text(592, 198, "The database refuses to show it", t["soft"], 20, 400, "middle"),
        f'<path d="M400 104V240" stroke="{t["accent"]}" stroke-width="4"/>',
        text(400, 92, "Pretend today is 28 Feb 2022", t["ink"], 21, 600, "middle"),
        text(32, 282, "1. Raise 10 alerts from the past alone.", t["ink"], 21),
        text(32, 316, "2. Then uncover the next year and mark each alert.", t["ink"], 21),
        text(32, 350, "3. Move on one week and repeat. The score covers 104 weeks.", t["ink"], 21),
    ]
    return 378, out


def steps(t):
    rows = [
        ("Drivers report problems", "About 1,000 new public reports arrive each week."),
        ("Faultline picks 10", "It learned from past recalls which patterns matter."),
        ("An AI agent investigates", "It searches the records and quotes the evidence."),
        ("History marks the answer", "Was that car recalled within a year?"),
    ]
    out = [f'<path d="M66 70V376" stroke="{t["line"]}" stroke-width="3"/>']
    for i, (head, note) in enumerate(rows):
        y = 70 + i * 102
        out.append(f'<circle cx="66" cy="{y}" r="28" fill="{t["accent"]}"/>')
        out.append(text(66, y + 9, str(i + 1), "#ffffff", 25, 700, "middle"))
        out.append(text(120, y - 4, head, t["ink"], 25, 700))
        out.append(text(120, y + 26, note, t["soft"], 21))
    return 446, out


def case(t):
    """A shortened real case file from the 60-alert test in experiment 004."""
    quotes = [
        ("“The transmission chain had snapped”", "Driver report 11430764"),
        ("“the car lurched forward but would not move”", "Driver report 11429435"),
    ]
    out = [
        text(32, 50, "Case file: Subaru Ascent", t["ink"], 27, 700),
        text(32, 82, "Engine and gearbox problems, as of 30 August 2021", t["soft"], 20),
        f'<rect x="608" y="26" width="160" height="40" rx="20" fill="{t["accent"]}"/>',
        text(688, 53, "Look closer", "#ffffff", 20, 700, "middle"),
        text(32, 130, "What drivers said", t["ink"], 21, 700),
    ]
    for i, (quote, source) in enumerate(quotes):
        y = 148 + i * 88
        out.append(f'<rect x="32" y="{y}" width="736" height="76" rx="10" fill="{t["hidden"]}"/>')
        out.append(text(52, y + 32, quote, t["ink"], 22, 600))
        out.append(text(52, y + 60, source, t["soft"], 18))
    out += [
        text(32, 358, "Could an earlier recall explain it?", t["ink"], 21, 700),
        text(32, 388, "The agent says no: those covered a sensor and a valve.", t["ink"], 21),
        f'<rect x="32" y="412" width="736" height="84" rx="10" fill="{t["tint"]}"/>',
        text(52, 447, "What happened next: recalled 101 days later", t["ink"], 22, 700),
        text(52, 477, "The clutch could engage before the chain was held tight.", t["ink"], 20),
    ]
    return 520, out


PICTURES = {"story": story, "steps": steps, "case": case, "results": results, "rewind": rewind}
for name, draw in PICTURES.items():
    for theme, t in THEMES.items():
        height, body = draw(t)
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 {height}" width="800" '
            f'height="{height}" font-family="{FONT}">\n'
            f'<rect x="1" y="1" width="798" height="{height - 2}" rx="14" fill="{t["bg"]}" '
            f'stroke="{t["line"]}"/>\n' + "\n".join(body) + "\n</svg>\n"
        )
        Path(__file__).with_name(f"{name}-{theme}.svg").write_text(svg)
