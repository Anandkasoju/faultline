"""Download NHTSA flat files and load them into the raw schema.

Personal fields (operator name, dealer contact, city, VIN) are never stored in the database.
The downloaded zips do contain them, so data/ stays out of git.
"""

import hashlib
import io
import json
import re
import zipfile
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import psycopg

from .components import normalize

BASE = "https://static.nhtsa.gov/odi/ffdd"
SOURCES: dict[str, list[str]] = {
    "complaints": [
        f"{BASE}/cmpl/COMPLAINTS_RECEIVED_2015-2019.zip",
        f"{BASE}/cmpl/COMPLAINTS_RECEIVED_2020-2024.zip",
        f"{BASE}/cmpl/COMPLAINTS_RECEIVED_2025-2026.zip",
    ],
    "recalls": [f"{BASE}/rcl/FLAT_RCL_POST_2010.zip"],
    "investigations": [f"{BASE}/inv/FLAT_INV.zip"],
}

# The file published on 2026-12-29 held complaints received through 2026-12-28.
COMPLAINT_DELAY = timedelta(days=1)


# Owners often write in because parts for a known recall are late. During the Takata recalls
# this was the largest group of complaints, and it says nothing about new defects.
CITES_RECALL = re.compile(
    r"takata recall|campaign num|recall notif|notification of (the )?recall", re.IGNORECASE
)


def download(root: Path) -> Path:
    """Save today's files in their own dated folder.

    NHTSA edits records in place, so these snapshots are the only true record of what was
    public on a given day.
    """
    folder = root / datetime.now(UTC).date().isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for kind, urls in SOURCES.items():
        for url in urls:
            target = folder / kind / url.rsplit("/", 1)[1]
            target.parent.mkdir(exist_ok=True)
            digest = hashlib.sha256()
            part = target.with_suffix(".part")
            with httpx.stream("GET", url, timeout=60, follow_redirects=True) as response:
                response.raise_for_status()
                with part.open("wb") as out:
                    for chunk in response.iter_bytes():
                        out.write(chunk)
                        digest.update(chunk)
            part.replace(target)
            manifest[f"{kind}/{target.name}"] = {"url": url, "sha256": digest.hexdigest()}
            print(f"downloaded {target}")
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return folder


def _date(value: str) -> date | None:
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except ValueError:
        return None


def _int(value: str, default: int | None = 0) -> int | None:
    return int(value) if value.isdigit() else default


def _year(value: str) -> int:
    return _int(value, 9999) or 9999


def _name(value: str) -> str:
    return " ".join(value.upper().split())


def parse_complaint(f: list[str]) -> tuple | None:
    received, added = _date(f[16]), _date(f[15])
    if f[45] != "V" or not received or not f[3] or not f[4]:
        return None
    return (
        f[1], _name(f[3]), _name(f[4]), _year(f[5]), normalize(f[11]), f[11],
        received, max(received, added or received) + COMPLAINT_DELAY,
        f[6] == "Y", f[8] == "Y", _int(f[9]), _int(f[10]), f[19],
        CITES_RECALL.search(f[19]) is not None,
    )  # fmt: skip


def parse_recall(f: list[str]) -> tuple | None:
    received, added = _date(f[15]), _date(f[16])
    if f[10] != "V" or not received:
        return None
    return (
        f[0], f[1], _name(f[2]), _name(f[3]), _year(f[4]), normalize(f[6]), f[6],
        received, max(received, added or received), _int(f[11], None), f[19],
    )  # fmt: skip


def parse_investigation(f: list[str]) -> tuple | None:
    opened = _date(f[6])
    if not opened:
        return None
    return (
        f[0], _name(f[1]), _name(f[2]), _year(f[3]), normalize(f[4]), f[4],
        opened, _date(f[7]), f[8], f[9], f[10],
    )  # fmt: skip


# kind -> (row parser, index of the make field, fields in the published layout)
LAYOUTS: dict[str, tuple[Callable[[list[str]], tuple | None], int, int]] = {
    "complaints": (parse_complaint, 3, 49),
    "recalls": (parse_recall, 2, 24),
    "investigations": (parse_investigation, 1, 11),
}


def read_rows(path: Path, kind: str, makes: set[str], stats: dict[str, int]) -> Iterator[tuple]:
    parse, make_index, width = LAYOUTS[kind]
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.lower().endswith(".txt"):
                continue
            with archive.open(name) as raw:
                for line in io.TextIOWrapper(
                    raw, encoding="cp1252", errors="replace", newline="\n"
                ):
                    stats["read"] += 1
                    fields = [v.strip() for v in line.rstrip("\r\n").replace("\0", "").split("\t")]
                    if len(fields) < width:
                        stats["malformed"] += 1
                        continue
                    if makes and _name(fields[make_index]) not in makes:
                        continue
                    row = parse(fields)
                    if row is None:
                        stats["skipped"] += 1
                    else:
                        yield row


def load(conn: psycopg.Connection, folder: Path, makes: Iterable[str] = ()) -> dict[str, dict]:
    """Replace the raw tables with the contents of one snapshot folder, in one transaction."""
    wanted = {_name(m) for m in makes}
    report = {}
    with conn.transaction(), conn.cursor() as cur:
        for kind in LAYOUTS:
            paths = sorted((folder / kind).glob("*.zip"))
            if not paths:
                raise FileNotFoundError(f"no {kind} zips in {folder / kind}")
            stats = {"read": 0, "malformed": 0, "skipped": 0}
            cur.execute(f"CREATE TEMP TABLE staging (LIKE raw.{kind}) ON COMMIT DROP")
            with cur.copy("COPY staging FROM STDIN") as copy:
                for path in paths:
                    for row in read_rows(path, kind, wanted, stats):
                        copy.write_row(row)
            cur.execute(f"TRUNCATE raw.{kind}")
            cur.execute(f"INSERT INTO raw.{kind} SELECT * FROM staging ON CONFLICT DO NOTHING")
            stats["loaded"] = cur.rowcount
            cur.execute("DROP TABLE staging")
            if not stats["loaded"] or stats["malformed"] > 0.01 * stats["read"]:
                raise ValueError(f"{kind} does not match the expected layout: {stats}")
            report[kind] = stats
    conn.execute("ANALYZE")
    conn.commit()
    return report
