"""Search the public records about one vehicle, as they stood on a given day.

Keyword ranking (BM25) with word stems. Word statistics come from the records being searched, so
nothing published later can influence a ranking.
"""

import math
from collections import Counter
from dataclasses import dataclass
from datetime import date

import psycopg

K1, B = 1.2, 0.75  # the usual BM25 settings

# One row per record. Open investigations have no summary yet, so their component stands in.
SOURCES = {
    "recall": """
        SELECT campaign AS id, min(known_from) AS day, max(defect) AS body
        FROM asof.recalls WHERE {vehicle} GROUP BY campaign""",
    "investigation": """
        SELECT action_number AS id, min(opened_date) AS day,
               coalesce(max(subject || '. ' || summary),
                        'Open: ' || string_agg(DISTINCT component_detail, ', ')) AS body
        FROM asof.investigations WHERE {vehicle} GROUP BY action_number""",
    "complaint": """
        SELECT odi_number AS id, min(known_from) AS day, min(narrative) AS body
        FROM asof.complaints WHERE {vehicle} GROUP BY odi_number""",
}
VEHICLE = """make = %(make)s AND model = %(model)s
        AND (%(year)s::int IS NULL OR model_year IN (%(year)s, 9999))"""


@dataclass(frozen=True)
class Hit:
    kind: str
    id: str
    day: date
    text: str
    score: float


def search(
    cur: psycopg.Cursor,
    kind: str,
    query: str,
    make: str,
    model: str,
    year: int | None = None,
    limit: int | None = 5,
) -> list[Hit]:
    """Records of one kind that share a word with `query`, best first. `cur` is from as_of()."""
    cur.execute(
        f"""
        WITH record AS ({SOURCES[kind].format(vehicle=VEHICLE)}),
        word AS (SELECT tsvector_to_array(to_tsvector('english', %(query)s)) AS wanted),
        indexed AS (SELECT *, to_tsvector('english', body) AS words FROM record)
        SELECT id, day, body, length(words),
               (SELECT json_object_agg(lexeme, cardinality(positions))
                FROM unnest(words) WHERE lexeme = ANY(wanted))
        FROM indexed, word ORDER BY day DESC, id
        """,
        {"query": query, "make": make.upper(), "model": model.upper(), "year": year},
    )
    rows = cur.fetchall()
    found = Counter(word for *_, counts in rows for word in counts or ())
    average = sum(length for *_, length, _ in rows) / len(rows) if rows else 0
    hits = []
    for id_, day, text, length, counts in rows:
        if not counts:
            continue
        score = 0.0
        for word, n in counts.items():
            rarity = math.log(1 + (len(rows) - found[word] + 0.5) / (found[word] + 0.5))
            score += rarity * n * (K1 + 1) / (n + K1 * (1 - B + B * length / average))
        hits.append(Hit(kind, id_, day, text, score))
    hits.sort(key=lambda h: -h.score)  # stable, so the newest record wins a tie
    return hits[:limit]
