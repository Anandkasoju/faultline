"""Build the guessing game from the dashboard's alerts. Run: python docs/play/make.py"""

import json
import random
import re
from pathlib import Path

HERE = Path(__file__).parent
DASHBOARD = HERE.parent / "dashboard" / "index.html"

# Alerts whose complaints describe the fault that was later recalled, and the quotes to show.
# Claude, an AI model, picked them by reading the dashboard. The other card in each round is
# drawn at random from the same week's alerts that had no matching recall.
RECALLED = [
    ("2022-02-28", "Hyundai Santa Cruz", "Power train", (0, 1)),
    ("2021-07-12", "KIA Sedona", "Electrical system", (0, 1)),
    ("2021-08-30", "Subaru Ascent", "Power train", (0, 2)),
    ("2021-09-13", "Tesla Model 3", "Forward collision avoidance", (0, 1)),
    ("2021-10-25", "Honda Ridgeline", "Structure", (1, 0)),
    ("2021-07-05", "Audi S7", "Engine", (0, 1)),
    ("2022-04-11", "RAM 1500", "Structure", (1, 0)),
    ("2021-10-04", "Volkswagen Atlas", "Fuel system", (0, 1)),
    ("2021-05-10", "Porsche Taycan", "Electrical system", (0, 1)),
    ("2022-07-25", "Jeep Wrangler", "Power train", (0, 1)),
    ("2021-04-26", "Hyundai Kona", "Engine", (0, 1)),
    ("2021-09-13", "Ford F-150", "Electrical system", (1, 0)),
    ("2021-02-08", "Audi Q5", "Electrical system", (1, 0)),
    ("2022-05-09", "Ford Mustang Mach E", "Electrical system", (0, 1)),
    ("2021-05-24", "RAM 2500", "Fuel system", (1, 2)),
    ("2022-08-08", "Volkswagen Taos", "Engine", (0, 2)),
    ("2021-05-10", "GMC Yukon", "Steering", (0, 1)),
    ("2022-06-06", "Honda CRF1100 Africa Twin", "Engine", (0, 1)),
    ("2021-02-01", "Hyundai Tucson", "Engine", (0, 1)),
    ("2022-06-20", "Volvo XC60", "Engine", (0, 2)),
]
# A game should not use reports of people being hurt. "recall" would give answers away.
SKIP = re.compile(
    r"recall|kill|fatal|deceased|death|injur|hospital|bruis|crash|collision|accident"
    r"|pedestrian|y\/o|case #|\b[A-Z]{2} \d{5}\b|\[removed\]|http",
    re.IGNORECASE,
)


def alerts() -> list[dict]:
    page = DASHBOARD.read_text()
    return json.loads(re.search(r'id="data">(.*?)</script>', page, re.DOTALL)[1])["weeks"]


def repair(text: str) -> str:
    """Fix quote marks that NHTSA's file broke, where the dashboard could not."""
    for bad, good in {"â€œ": "“", "â€™": "’", "â€�": "”", "â€": "”"}.items():
        text = text.replace(bad, good)
    return text


def card(alert: dict, quotes: list[dict]) -> dict:
    return {
        "vehicle": alert["vehicle"],
        "part": alert["part"],
        "recent": alert["recent"],
        "quotes": [repair(q["text"]) for q in quotes],
        "recall": alert["recall"],
    }


def rounds(weeks: list[dict]) -> list[dict]:
    pick, found, used = random.Random(1), [], {vehicle for _, vehicle, _, _ in RECALLED}
    for day, vehicle, part, shown in RECALLED:
        week = next(w["alerts"] for w in weeks if w["day"] == day)
        rank, hit = next(
            (i, a) for i, a in enumerate(week) if (a["vehicle"], a["part"]) == (vehicle, part)
        )
        others = []
        for i, a in enumerate(week):
            clean = [q for q in a["quotes"] if len(q["text"]) > 60 and not SKIP.search(q["text"])]
            if not a["recall"] and a["vehicle"] not in used and len(clean) >= 2:
                others.append((i, a, clean[:2]))
        other_rank, other, quotes = pick.choice(others)
        used.add(other["vehicle"])
        cards = [card(hit, [hit["quotes"][i] for i in shown]), card(other, quotes)]
        answer = pick.randrange(2)
        found.append(
            {
                "day": day,
                "cards": cards[::-1] if answer else cards,
                "answer": answer,
                "model": rank < other_rank,  # did the model rank the recalled one higher?
            }
        )
    return found


def model_pairs(weeks: list[dict]) -> tuple[int, int]:
    """How often the model ranked a recalled alert above an unrecalled one from the same week."""
    right = total = 0
    for week in weeks:
        hits = [bool(a["recall"]) for a in week["alerts"]]
        for i, hit in enumerate(hits):
            if hit:
                total += hits.count(False)
                right += hits[i:].count(False)
    return right, total


def build() -> str:
    weeks = alerts()
    right, total = model_pairs(weeks)
    data = {"rounds": rounds(weeks), "right": right, "total": total}
    packed = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")
    return (HERE / "template.html").read_text().replace("__DATA__", packed)


if __name__ == "__main__":
    (HERE / "index.html").write_text(build())
