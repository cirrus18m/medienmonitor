"""Build daten.json for the page "Medienmonitor": topics of the last 24 hours by group.

Shares are per group: articles of the group on the topic / all articles of the group in
the window (in percent), so groups with many feeds do not dominate. The same holds per
medium ("medien", "anzahl_medium"): articles of the medium on the topic / all its articles.
Each medium also carries its home page (``domain`` from feeds.yaml) and its latest
headlines of the window (``neueste``, any topic). ``kategorien`` holds the TOP-Themen
and Blasen-Themen (see bubbles.py).
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from medienmonitor import bubbles, store
from medienmonitor.topics import ALL_MEDIA, NEW_MEDIA, OTHER, TopicList

SCHEMA = 1
WINDOW_HOURS = 24
MIN_ARTICLES = 5
MIN_ARTICLES_NEW = 3  # filter "nur neue Medien": far fewer headlines
NEW_CAMP = "alternativ"  # lager of the new media
MIN_SOURCES = 2
MAX_TOPICS = 40
LATEST_PER_MEDIUM = 10
TREND_HOURS = 6  # compare the last 6 hours with the 6 hours before
FIRST_SEEN_HOURS = 48  # a topic is "new" if its first headline of this span is recent
CAMPS = ("links", "mitte", "rechts", "alternativ")
SPECTRA = ("links", "mitte-links", "mitte", "mitte-rechts", "rechts", "unklar")
BERLIN = ZoneInfo("Europe/Berlin")


_time = store.row_time


def window_rows(
    data_dir: Path, now: datetime, hours: int = WINDOW_HOURS, start: datetime | None = None
) -> list[dict]:
    """Headlines of the last ``hours`` hours, or since ``start`` if given."""
    begin = start if start is not None else now - timedelta(hours=hours)
    limit = begin.astimezone(UTC).isoformat(timespec="seconds")
    days = (now - begin).days + 2
    return [row for row in store.read_days(data_dir, now.date(), days) if _time(row) >= limit]


def start_of_day(now: datetime) -> datetime:
    """Midnight of today in Berlin (filter "nur heute")."""
    local = now.astimezone(BERLIN)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def _shares(counts: Counter, totals: Counter, keys: tuple[str, ...]) -> dict[str, float]:
    return {k: round(100 * counts[k] / totals[k], 1) if totals[k] else 0.0 for k in keys}


def _topic_name(topics: TopicList, topic_id: str | None) -> str | None:
    topic_id = topics.resolve(topic_id)
    if not topic_id or topic_id == OTHER or topic_id not in topics.themen:
        return None
    return topics.themen[topic_id]["name"]


def _valid_topic(topics: TopicList, row: dict, field: str = ALL_MEDIA.field) -> str | None:
    topic_id = topics.resolve(row.get(field))
    if (
        topic_id
        and topic_id != OTHER
        and topic_id in topics.themen
        and not topics.themen[topic_id].get("aufgeloest")
    ):
        return topic_id
    return None


def _side(rows: list[dict], only_new: bool, only_old: bool) -> list[dict]:
    """Headlines of the new media, of the old media or of all media."""
    if only_new:
        return [row for row in rows if row["lager"] == NEW_CAMP]
    if only_old:
        return [row for row in rows if row["lager"] != NEW_CAMP]
    return rows


def topic_trends(
    rows: list[dict], topics: TopicList, now: datetime, field: str = ALL_MEDIA.field
) -> dict[str, dict]:
    """Per topic: headlines in the last TREND_HOURS and in the TREND_HOURS before, and the
    first and last headline in ``rows`` (the last FIRST_SEEN_HOURS hours)."""
    recent = (now - timedelta(hours=TREND_HOURS)).astimezone(UTC).isoformat(timespec="seconds")
    before = (now - timedelta(hours=2 * TREND_HOURS)).astimezone(UTC).isoformat(timespec="seconds")
    result: dict[str, dict] = {}
    for row in rows:
        topic_id = _valid_topic(topics, row, field)
        if not topic_id:
            continue
        moment = _time(row)
        entry = result.setdefault(
            topic_id, {"letzte_6h": 0, "vorher_6h": 0, "erste": moment, "letzte": moment}
        )
        if moment >= recent:
            entry["letzte_6h"] += 1
        elif moment >= before:
            entry["vorher_6h"] += 1
        entry["erste"] = min(entry["erste"], moment)
        entry["letzte"] = max(entry["letzte"], moment)
    return result


def build_payload(
    data_dir: Path,
    now: datetime | None = None,
    domains: dict[str, str] | None = None,
    start: datetime | None = None,
    categories: bool = True,
    only_new: bool = False,
    only_old: bool = False,
) -> dict:
    """Topics of the last WINDOW_HOURS hours, or since ``start`` (filter "nur heute").

    ``domains``: medium name -> home page (feeds.yaml), shown as link in the chart.
    ``categories``: add the TOP- and Blasen-Themen (bubbles.py).
    ``only_new``: only headlines of the new media (lager NEW_CAMP), so that their topics
    are not drowned by the many headlines of the old media; lower thresholds. Their topics
    come from the separate clustering of the new media (topics.NEW_MEDIA).
    ``only_old``: only headlines of the old media (all other camps), with the topics of all
    media; the page shows new and old media side by side.
    """
    if only_new and only_old:
        raise ValueError("only_new und only_old schließen sich aus")
    now = now or datetime.now(UTC)
    domains = domains or {}
    scope = NEW_MEDIA if only_new else ALL_MEDIA
    topics = TopicList.load(data_dir, scope)
    rows = _side(window_rows(data_dir, now, start=start), only_new, only_old)
    min_articles = MIN_ARTICLES_NEW if only_new else MIN_ARTICLES
    per_camp = Counter(row["lager"] for row in rows)
    per_spectrum = Counter(row["spektrum"] for row in rows)
    media: dict[str, dict] = {}
    for row in rows:
        medium = media.setdefault(
            row["quelle"],
            {
                "name": row["quelle"],
                "lager": row["lager"],
                "spektrum": row["spektrum"],
                "land": row["land"],
                "domain": domains.get(row["quelle"]),
                "artikel": 0,
                "neueste": [],
            },
        )
        medium["artikel"] += 1
        medium["neueste"].append(row)
    for medium in media.values():
        latest = sorted(medium["neueste"], key=_time, reverse=True)[:LATEST_PER_MEDIUM]
        medium["neueste"] = [
            {
                "titel": r["titel"],
                "url": r["url"],
                "zeit": _time(r),
                "thema": _topic_name(topics, r.get(scope.field)),
            }
            for r in latest
        ]

    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        topic_id = _valid_topic(topics, row, scope.field)
        if topic_id:
            grouped[topic_id].append(row)
    recent = _side(window_rows(data_dir, now, FIRST_SEEN_HOURS), only_new, only_old)
    trends = topic_trends(recent, topics, now, scope.field)

    entries = []
    for topic_id, items in grouped.items():
        if len(items) < min_articles or len({r["quelle"] for r in items}) < MIN_SOURCES:
            continue
        camps = Counter(r["lager"] for r in items)
        spectra = Counter(r["spektrum"] for r in items)
        items.sort(key=_time, reverse=True)
        entries.append(
            {
                "id": topic_id,
                "name": topics.themen[topic_id]["name"],
                "beschreibung": topics.themen[topic_id]["beschreibung"],
                "anzahl_gesamt": len(items),
                "quellen": len({r["quelle"] for r in items}),
                "anzahl": {"lager": dict(camps), "spektrum": dict(spectra)},
                "anzahl_medium": dict(Counter(r["quelle"] for r in items)),
                "trend": trends.get(topic_id),
                "anteil_pct": {
                    "lager": _shares(camps, per_camp, CAMPS),
                    "spektrum": _shares(spectra, per_spectrum, SPECTRA),
                },
                "artikel": [
                    {
                        "quelle": r["quelle"],
                        "lager": r["lager"],
                        "spektrum": r["spektrum"],
                        "titel": r["titel"],
                        "url": r["url"],
                        "zeit": _time(r),
                    }
                    for r in items
                ],
            }
        )
    entries.sort(key=lambda e: (e["anzahl_gesamt"], e["quellen"]), reverse=True)
    assigned = sum(1 for r in rows if r.get(scope.field))
    return {
        "schema": SCHEMA,
        "stand": now.astimezone(BERLIN).isoformat(timespec="minutes"),
        "fenster_stunden": WINDOW_HOURS,
        "fenster": "heute" if start is not None else "24h",
        "nur_neue_medien": only_new,
        "nur_alte_medien": only_old,
        "min_artikel": min_articles,
        "seit": (start or now - timedelta(hours=WINDOW_HOURS))
        .astimezone(BERLIN)
        .isoformat(timespec="minutes"),
        "gruppen": {
            "lager": [c for c in CAMPS if not only_old or c != NEW_CAMP],
            "spektrum": list(SPECTRA),
        },
        "artikel_je_gruppe": {"lager": dict(per_camp), "spektrum": dict(per_spectrum)},
        "artikel_gesamt": len(rows),
        "artikel_zugeordnet": assigned,
        "quellen_gesamt": len(media),
        "medien": sorted(media.values(), key=lambda m: m["name"]),
        "themen": entries[:MAX_TOPICS],
        "kategorien": (
            bubbles.categories(window_rows(data_dir, now, bubbles.BUBBLE_HOURS), topics, now)
            if categories
            else None
        ),
    }


def write_payload(payload: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), "utf-8")
