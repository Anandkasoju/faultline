"""Write a replay's alerts to one web page that opens without a server."""

import json
import re
from datetime import date, timedelta
from importlib.resources import files

import psycopg

from .detectors import RECENT_DAYS
from .replay import Alert, Outcome, matches

MONTH = 30  # days in one bar
MONTHS_BEFORE, MONTHS_AFTER = 24, 12
QUOTES = 3
QUOTE_CHARS = 240
CONTACT = re.compile(  # phone numbers, email addresses and full VINs
    r"\(?\b\d{3}\)?[-. ]*\d{3}[-. ]+\d{4}\b|\b\d{10}\b|\S+@\S+\.\w+|\b[A-HJ-NPR-Z0-9]{17}\b",
    re.IGNORECASE,
)


def tidy(text: str, limit: int) -> str:
    """One line cut at a word, with contact details removed and NHTSA's broken quotes repaired."""
    try:
        text = text.encode("cp1252").decode()
    except UnicodeError:
        pass
    text = CONTACT.sub("[removed]", " ".join(text.split()))
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def name(text: str) -> str:
    """HYUNDAI SANTA CRUZ becomes Hyundai Santa Cruz. Short codes such as BMW stay as they are."""
    return " ".join(w.capitalize() if w.isalpha() and len(w) > 3 else w for w in text.split())


def build(
    conn: psycopg.Connection, alerts: list[Alert], outcomes: list[Outcome], end: date, horizon: int
) -> dict:
    """Every alert that had a full `horizon` to be proved right, grouped by week."""
    weeks: dict[str, list[dict]] = {}
    for alert in alerts:
        if alert.day + timedelta(days=horizon) <= end:
            entry = _entry(conn, alert, outcomes, horizon)
            weeks.setdefault(alert.day.isoformat(), []).append(entry)
    return {
        "before": MONTHS_BEFORE,
        "weeks": [{"day": day, "alerts": found} for day, found in weeks.items()],
    }


def _entry(conn: psycopg.Connection, alert: Alert, outcomes: list[Outcome], horizon: int) -> dict:
    cluster, day = alert.cluster, alert.day
    rows = conn.execute(
        """
        SELECT odi_number, min(known_from), min(model_year), min(narrative) FROM raw.complaints
        WHERE (make, model, component) = (%s, %s, %s) AND NOT cites_recall
          AND known_from > %s AND known_from <= %s
        GROUP BY odi_number ORDER BY 2 DESC, 1
        """,
        (
            *cluster.key,
            day - timedelta(days=MONTHS_BEFORE * MONTH),
            day + timedelta(days=MONTHS_AFTER * MONTH),
        ),
    ).fetchall()
    months = [0] * (MONTHS_BEFORE + MONTHS_AFTER)
    for _, known, *_ in rows:
        months[MONTHS_BEFORE - 1 - (day - known).days // MONTH] += 1
    recent = [r for r in rows if day - timedelta(days=RECENT_DAYS) < r[1] <= day]
    found = [o for o in outcomes if matches(alert, o, horizon)]
    recall = None
    if found:
        first = min(found, key=lambda o: o.received)
        defect, affected = conn.execute(
            "SELECT max(defect), max(affected) FROM raw.recalls WHERE campaign = %s",
            (first.campaign,),
        ).fetchone()
        recall = {
            "id": first.campaign,
            "day": first.received.isoformat(),
            "after": (first.received - day).days,
            "affected": affected,
            "text": tidy(defect, 420),
        }
    return {
        "vehicle": f"{name(cluster.make)} {name(cluster.model)}",
        "part": cluster.component.capitalize(),
        "recent": cluster.recent,
        "months": months,
        "quotes": [
            {
                "id": odi,
                "day": known.isoformat(),
                "year": None if year == 9999 else year,
                "text": tidy(text, QUOTE_CHARS),
            }
            for odi, known, year, text in recent[:QUOTES]
        ],
        "recall": recall,
    }


def render(data: dict) -> str:
    page = files("faultline").joinpath("dashboard.html").read_text()
    # "<" is escaped so that no complaint text can close the script tag.
    packed = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")
    return page.replace("__DATA__", packed)
