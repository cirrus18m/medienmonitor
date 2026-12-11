"""Build grafik.html: the charts of the Medienmonitor as one HTML file.

deutschlandmonitor.info embeds the file on its page "Medienmonitor" (iframe, same
domain). New and old media get charts and lists of headlines of their own: first the new
media, then the old; on wide screens the lists stand side by side (new media on the
left). The charts are made here with Plotly; the page only adds the switches and the
list of headlines (with links) for a clicked cell. plotly.min.js comes from the same
server (``/assets/plotly.min.js`` of deutschlandmonitor), so the browser asks no third
party. Headlines and URLs come from foreign feeds: the page script sets them only via
textContent and allows only http(s) links.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import plotly.graph_objects as go

# colors.py of deutschlandmonitor: white -> BLUE for ordered values, NEUTRAL text.
BLUE = "#0077BB"
NEUTRAL = "#1B1B1B"
GREY = "#767676"
SCALE = [[0, "#FFFFFF"], [1, BLUE]]
FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"
PLOTLY_SRC = "/assets/plotly.min.js"

MAX_TOPIC_ROWS = 20  # views by group: topics as rows
MAX_TOPIC_COLUMNS = 15  # view by medium: topics as columns
MAX_HOVER_TITLES = 12  # headlines listed in the hover box of a cell
NEW_MEDIA = "alternativ"  # lager of media that position themselves against the rest
NEW_MEDIA_LABEL = "Neue Medien"
OLD_MEDIA_LABEL = "Alte Medien"
BERLIN = ZoneInfo("Europe/Berlin")
SPECTRUM_ORDER = ("links", "mitte-links", "mitte", "mitte-rechts", "rechts", "unklar")
LABELS = {
    "lager": {"links": "links", "mitte": "Mitte", "rechts": "rechts", "alternativ": "alternativ"},
    "spektrum": {
        "links": "links",
        "mitte-links": "Mitte-links",
        "mitte": "Mitte",
        "mitte-rechts": "Mitte-rechts",
        "rechts": "rechts",
        "unklar": "unklar",
    },
}
SOURCE = (
    "Quelle: RSS-Schlagzeilen der beobachteten Medien; Zuordnung zu Themen automatisch durch "
    "KI (Claude); Einordnung der Medien: eigene Einschätzung"
)


def shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _number(count: int) -> str:
    """Cell label: the number of headlines, empty for none."""
    return str(count) if count > 0 else ""


def _layout(height: int, **extra) -> dict:
    return {
        "template": "plotly_white",
        "height": height,
        "margin": {"l": 10, "r": 10, "t": 10, "b": 10},
        "separators": ",.",
        "font": {"family": FONT, "size": 12, "color": NEUTRAL},
        "paper_bgcolor": "#FFFFFF",
        "plot_bgcolor": "#FFFFFF",
        **extra,
    }


def sort_key(name: str) -> str:
    """Alphabetical order as in German lists: umlauts like their base letter."""
    text = name.casefold()
    for umlaut, base in (("ä", "a"), ("ö", "o"), ("ü", "u"), ("ß", "ss")):
        text = text.replace(umlaut, base)
    return text


def media_order(media: list[dict]) -> list[dict]:
    """New media first, then old media; each group alphabetical."""
    return sorted(media, key=lambda m: (m["lager"] != NEW_MEDIA, sort_key(m["name"])))


def safe_url(url: str | None) -> str | None:
    """Only http(s) addresses become links."""
    if not url:
        return None
    parts = urlsplit(url)
    return url if parts.scheme in ("http", "https") and parts.netloc else None


WEEKDAYS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


def _clock(moment: str) -> str:
    """Weekday and time in Berlin, as in the headline list of the page ("Di 13:17")."""
    local = datetime.fromisoformat(moment).astimezone(BERLIN)
    return f"{WEEKDAYS[local.weekday()]} {local:%H:%M}"


def hover_titles(articles: list[dict]) -> str:
    """Headlines of a cell for the hover box (escaped, newest first)."""
    lines = [
        f"{_clock(a['zeit'])} {escape(shorten(a['titel'], 90))}"
        for a in articles[:MAX_HOVER_TITLES]
    ]
    if len(articles) > MAX_HOVER_TITLES:
        lines.append(f"… und {len(articles) - MAX_HOVER_TITLES} weitere")
    return "<br>".join(lines)


GREEN = "#117733"
RED = "#B2182B"
NEW_HOURS = 6  # "neu": first headline (of the last 48 hours) at most 6 hours ago
NEW_FILTERS = (0, 3, 6)  # filter buttons: all topics, new for 3 hours, new for 6 hours
TREND_FACTOR = 1.5  # rising/falling: at least 1.5 times more/less than 6 hours before
TREND_MIN = 3  # ... and at least 3 headlines in the busier half
TREND_MARKS = {  # key: label in the chart, colour, explanation
    "neu": ("neu", BLUE, "neues Thema: erste Schlagzeile vor höchstens 6 Stunden"),
    "steigend": ("↑", GREEN, "häufiger als in den 6 Stunden davor"),
    "fallend": ("↓", RED, "seltener als in den 6 Stunden davor"),
    "ruhig": ("ruhig", GREY, "keine Schlagzeile in den letzten 6 Stunden"),
}


def trend_of(topic: dict, now: datetime) -> str | None:
    """neu, steigend, fallend, ruhig or None, from ``topic["trend"]`` (publish.py)."""
    trend = topic.get("trend")
    if not trend:
        return None
    if datetime.fromisoformat(trend["erste"]) >= now - timedelta(hours=NEW_HOURS):
        return "neu"
    last, before = trend["letzte_6h"], trend["vorher_6h"]
    if last == 0:
        return "ruhig"
    if last >= TREND_MIN and last >= TREND_FACTOR * max(before, 1):
        return "steigend"
    if before >= TREND_MIN and last * TREND_FACTOR <= before:
        return "fallend"
    return None


def topic_label(topic: dict, now: datetime, limit: int) -> str:
    """Axis label: trend mark (coloured) and the shortened, escaped name."""
    name = escape(shorten(topic["name"], limit))
    mark = trend_of(topic, now)
    if not mark:
        return name
    text, color, _ = TREND_MARKS[mark]
    return f"<span style='color:{color}'><b>{escape(text)}</b></span> {name}"


def trend_text(topic: dict, now: datetime) -> str:
    """Hover line on the trend (escaped)."""
    trend = topic.get("trend")
    if not trend:
        return ""
    mark = trend_of(topic, now)
    first = f"{_clock(trend['erste'])}"
    text = (
        f"letzte 6 Stunden: {trend['letzte_6h']}, 6 Stunden davor: {trend['vorher_6h']} "
        f"Schlagzeilen · erste Meldung {first}"
    )
    if mark:
        text = f"{TREND_MARKS[mark][0]}: {TREND_MARKS[mark][2]} · " + text
    return escape(text)


def medium_label(medium: dict) -> str:
    """Tick label: name, a link to the home page, spectrum and number of headlines."""
    spectrum = LABELS["spektrum"].get(medium["spektrum"], medium["spektrum"])
    url = safe_url(medium.get("domain"))
    link = f' <a href="{escape(url)}" target="_blank" style="color:{BLUE}">↗</a>' if url else ""
    return (
        f"{escape(medium['name'])}{link} <span style='color:{GREY}'>· "
        f"{spectrum} · {medium['artikel']}</span>"
    )


def figure_by_medium(payload: dict) -> go.Figure:
    """Rows = media (new media on top), columns = topics; value = number of the medium's
    headlines on the topic. The hover box lists these headlines."""
    columns = payload["themen"][:MAX_TOPIC_COLUMNS]
    now = datetime.fromisoformat(payload["stand"])
    trends = [trend_text(topic, now) for topic in columns]
    media = list(reversed(media_order(payload["medien"])))  # Plotly draws rows bottom-up
    z, text, custom = [], [], []
    for medium in media:
        row_z, row_text, row_custom = [], [], []
        for topic, trend in zip(columns, trends, strict=True):
            count = topic.get("anzahl_medium", {}).get(medium["name"], 0)
            articles = [a for a in topic["artikel"] if a["quelle"] == medium["name"]]
            row_z.append(count)
            row_text.append(_number(count))
            spectrum = LABELS["spektrum"].get(medium["spektrum"], medium["spektrum"])
            titles = (
                hover_titles(articles)
                if articles
                else "Keine Schlagzeile zum Thema.<br>Klick: die letzten 10 Schlagzeilen "
                "des Mediums"
            )
            row_custom.append(
                [
                    count,
                    medium["artikel"],
                    escape(topic["name"]),
                    spectrum,
                    topic["id"],
                    medium["name"],
                    titles,
                    escape(medium["name"]),
                    trend,
                ]
            )
        z.append(row_z)
        text.append(row_text)
        custom.append(row_custom)

    old = sum(1 for m in media if m["lager"] != NEW_MEDIA)
    figure = go.Figure(
        go.Heatmap(
            x=list(range(len(columns))),
            y=list(range(len(media))),
            z=z,
            text=text,
            texttemplate="%{text}",
            textfont={"size": 10},
            customdata=custom,
            colorscale=SCALE,
            zmin=0,
            xgap=1,
            ygap=1,
            showscale=False,
            hoverongaps=False,
            hoverlabel={"bgcolor": "#FFFFFF", "bordercolor": GREY, "align": "left"},
            hovertemplate=(
                "<b>%{customdata[7]}</b>: %{customdata[2]} · %{z} Schlagzeilen "
                "(von %{customdata[1]} des Mediums)<br>"
                "<span style='color:" + GREY + "'>%{customdata[6]}</span><br>"
                "<i>%{customdata[8]}</i><extra></extra>"
            ),
        )
    )
    # Both groups in one chart: label them and draw a line between them. The page shows
    # them in separate charts with their own headings, so this is for daten.json as a whole.
    both = 0 < old < len(media)
    band = {"xref": "paper", "x": 1, "xanchor": "left", "textangle": 90, "showarrow": False}
    annotations = []
    if both:
        annotations.append({**band, "y": (old - 1) / 2, "text": OLD_MEDIA_LABEL, "yref": "y"})
        annotations.append(
            {**band, "y": (old + len(media) - 1) / 2, "text": NEW_MEDIA_LABEL, "yref": "y"}
        )
    shapes = []
    if both:
        shapes.append(
            {
                "type": "line",
                "xref": "paper",
                "x0": 0,
                "x1": 1,
                "yref": "y",
                "y0": old - 0.5,
                "y1": old - 0.5,
                "line": {"color": NEUTRAL, "width": 2},
            }
        )
    figure.update_layout(
        **_layout(
            230 + 22 * len(media),
            margin={"l": 10, "r": 28 if both else 10, "t": 10, "b": 10},
            annotations=annotations,
            shapes=shapes,
            meta={
                # names without link, spectrum and count, for narrow screens
                "kurz": [escape(shorten(m["name"], 18)) for m in media],
                # row -> medium, for clicks on the name
                "medien": [m["name"] for m in media],
            },
            xaxis={
                "side": "top",
                "fixedrange": True,
                "automargin": True,
                "tickangle": -40,
                "tickvals": list(range(len(columns))),
                "ticktext": [topic_label(t, now, 30) for t in columns],
            },
            yaxis={
                "fixedrange": True,
                "automargin": True,
                "tickvals": list(range(len(media))),
                "ticktext": [medium_label(m) for m in media],
            },
        )
    )
    return figure


def figure_by_group(payload: dict, grouping: str) -> go.Figure:
    """Rows = topics (largest on top), columns = groups (lager or spektrum) with headlines."""
    totals = payload["artikel_je_gruppe"][grouping]
    groups = [g for g in payload["gruppen"][grouping] if totals.get(g)]
    rows = list(reversed(payload["themen"][:MAX_TOPIC_ROWS]))
    now = datetime.fromisoformat(payload["stand"])
    labels = [LABELS[grouping].get(g, g) for g in groups]
    z, text, custom = [], [], []
    for topic in rows:
        counts = [topic["anzahl"][grouping].get(g, 0) for g in groups]
        z.append(counts)
        text.append([_number(v) for v in counts])
        custom.append(
            [
                [
                    topic["anzahl"][grouping].get(g, 0),
                    totals.get(g, 0),
                    topic["name"],
                    label,
                    topic["id"],
                    g,
                    trend_text(topic, now),
                ]
                for g, label in zip(groups, labels, strict=True)
            ]
        )
    figure = go.Figure(
        go.Heatmap(
            x=labels,
            y=list(range(len(rows))),
            z=z,
            text=text,
            texttemplate="%{text}",
            customdata=custom,
            colorscale=SCALE,
            zmin=0,
            xgap=2,
            ygap=2,
            showscale=False,
            hoverongaps=False,
            hovertemplate=(
                "<b>%{customdata[2]}</b><br>%{customdata[3]}: %{z} Schlagzeilen "
                "(von %{customdata[1]} der Gruppe)<br><i>%{customdata[6]}</i><extra></extra>"
            ),
        )
    )
    figure.update_layout(
        **_layout(
            90 + 28 * len(rows),
            xaxis={"side": "top", "fixedrange": True, "automargin": True, "tickangle": 0},
            yaxis={
                "fixedrange": True,
                "automargin": True,
                "tickvals": list(range(len(rows))),
                "ticktext": [topic_label(t, now, 45) for t in rows],
            },
        )
    )
    return figure


VIEWS = (
    ("medium", "je Medium"),
    ("lager", "nach Lager"),
    ("spektrum", "nach Spektrum"),
)
NOTES = {
    "medium": (
        "Zahl der Schlagzeilen je Medium und Thema in den letzten 24 Stunden, Medien "
        "alphabetisch; hinter dem Namen ↗ (Website), Spektrum und Zahl aller Schlagzeilen "
        "des Mediums. Medien mit vielen Meldungen fallen stärker "
        "ins Gewicht. Ein Feld mit Zahl anklicken: die Schlagzeilen mit Links; ein leeres "
        "Feld oder den Namen anklicken: die letzten 10 Schlagzeilen des Mediums."
    ),
    "lager": "Zahl der Schlagzeilen je Lager und Thema in den letzten 24 Stunden.",
    "spektrum": "Zahl der Schlagzeilen je Spektrum und Thema in den letzten 24 Stunden.",
}


def _articles(payload: dict) -> dict:
    """Topic id -> name, description, trend and articles (only what the list needs)."""
    now = datetime.fromisoformat(payload["stand"])
    return {
        t["id"]: {
            "name": t["name"],
            "beschreibung": t["beschreibung"],
            "erste": (t.get("trend") or {}).get("erste"),
            "marke": TREND_MARKS[mark][0] if (mark := trend_of(t, now)) else "",
            "artikel": [
                [a["quelle"], a["spektrum"], a["lager"], a["titel"], a["url"], a["zeit"]]
                for a in t["artikel"]
            ],
        }
        for t in payload["themen"]
    }


def _media(payload: dict) -> dict:
    """Medium name -> home page and latest headlines (for clicks on name or empty cell)."""
    return {
        m["name"]: {
            "domain": safe_url(m.get("domain")),
            "neueste": [
                [a["titel"], a["url"], a["zeit"], a.get("thema")] for a in m.get("neueste", [])
            ],
        }
        for m in payload.get("medien", [])
    }


def _json(value) -> str:
    """JSON safe inside <script>: no closing tag or HTML comment can appear."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


WINDOWS = (("24h", "letzte 24 Stunden"), ("heute", "nur heute"))
# The two sides of the page: key in daten.json per window, heading, note.
SIDES = {
    "neu": (
        NEW_MEDIA_LABEL,
        "Die neuen Medien veröffentlichen weit weniger Schlagzeilen als die alten. Damit "
        "ihre Themen nicht untergehen, bildet die KI für sie eigene Themen, nur aus ihren "
        "Schlagzeilen; ein Thema erscheint ab 3 Schlagzeilen aus 2 Medien. Gleiche "
        "Ereignisse können darum bei neuen und alten Medien unterschiedlich heißen.",
    ),
    "alt": (
        OLD_MEDIA_LABEL,
        "Themen aller Medien, gezählt nur die Schlagzeilen der alten Medien; ein Thema "
        "erscheint ab 5 Schlagzeilen aus 2 Medien.",
    ),
}
PAYLOAD_KEYS = {  # (window, side) -> key in daten.json
    ("24h", "neu"): "neu",
    ("24h", "alt"): "alt",
    ("heute", "neu"): "heute_neu",
    ("heute", "alt"): "heute_alt",
}
SIDE_SECTION = """<section class="seite" data-seite="{key}">
<h2>{title}</h2>
<p class="stand umfang"></p>
<p class="hinweis">{note}</p>
<div class="scroll"><div class="grafik"></div></div>
</section>"""
SIDE_COLUMN = """<div class="spalte" data-seite="{key}">
<h3>{title}</h3>
<ul class="themen"></ul>
<div class="artikel" aria-live="polite"></div>
</div>"""


def _window(payload: dict) -> dict:
    """Figures, notes, topics and media of one side (new or old media) in one window."""
    figures = {}
    if payload.get("medien"):
        figures["medium"] = figure_by_medium(payload).to_plotly_json()
    if not payload.get("nur_neue_medien"):  # one camp only: nothing to compare
        figures["lager"] = figure_by_group(payload, "lager").to_plotly_json()
    figures["spektrum"] = figure_by_group(payload, "spektrum").to_plotly_json()
    total = f"{payload['artikel_gesamt']:,}".replace(",", ".")
    if payload.get("nur_neue_medien"):
        media = " neuen"
    elif payload.get("nur_alte_medien"):
        media = " alten"
    else:
        media = ""
    today = payload.get("fenster") == "heute"
    span = "heute seit 0:00 Uhr" if today else f"letzte {payload['fenster_stunden']} Stunden"
    return {
        "umfang": (
            f"{total} Schlagzeile{'' if payload['artikel_gesamt'] == 1 else 'n'} aus "
            f"{payload['quellen_gesamt']}{media} "
            + ("Medium" if payload["quellen_gesamt"] == 1 else "Medien")
        ),
        "figures": figures,
        "notes": {
            key: NOTES[key].replace("in den letzten 24 Stunden", span) if today else NOTES[key]
            for key in figures
        },
        "themen": _articles(payload),
        "medien": _media(payload),
        "jetzt": payload["stand"],
        "reihenfolge": [t["id"] for t in payload["themen"][:MAX_TOPIC_ROWS]],
    }


def _stand(payload: dict, window: str) -> str:
    stand = datetime.fromisoformat(payload["stand"])
    span = (
        "heute seit 0:00 Uhr"
        if window == "heute"
        else f"letzte {payload['fenster_stunden']} Stunden"
    )
    return f"Stand: {stand:%d.%m.%Y, %H:%M} Uhr · {span}"


def render_html(payload: dict) -> str:
    """grafik.html: new and old media in separate charts and lists of headlines.

    The sides come from ``payload["neu"]``, ``payload["alt"]`` and, for the filter
    "nur heute", ``payload["heute_neu"]`` and ``payload["heute_alt"]`` (publish.py); a
    side without data is left out.
    """
    windows: dict[str, dict] = {}
    for (window, side), key in PAYLOAD_KEYS.items():
        if payload.get(key):
            windows.setdefault(window, {"stand": _stand(payload[key], window)})[side] = _window(
                payload[key]
            )
    if "24h" not in windows:
        raise ValueError("daten.json enthält weder neue noch alte Medien (neu, alt)")
    sides = [key for key in SIDES if key in windows["24h"]]
    figures = {view for side in sides for view in windows["24h"][side]["figures"]}
    buttons = "".join(
        f'<button type="button" data-view="{key}">{escape(label)}</button>'
        for key, label in VIEWS
        if key in figures
    )
    window_buttons = (
        '<div class="schalter zeitraum" role="group" aria-label="Zeitraum">'
        + "".join(
            f'<button type="button" data-window="{key}" aria-pressed="{str(key == "24h").lower()}">'
            f"{escape(label)}</button>"
            for key, label in WINDOWS
            if key in windows
        )
        + "</div>"
        if "heute" in windows
        else ""
    )
    media_buttons = (
        '<div class="schalter medienauswahl" role="group" aria-label="Medien">'
        '<button type="button" data-medien="alle" aria-pressed="true">alle Medien</button>'
        '<button type="button" data-medien="neu" aria-pressed="false">nur neue Medien</button>'
        '<button type="button" data-medien="alt" aria-pressed="false">nur alte Medien</button>'
        "</div>"
        if len(sides) == 2
        else ""
    )
    new_buttons = "".join(
        f'<button type="button" data-neu="{hours}" aria-pressed="{str(hours == 0).lower()}">'
        + ("alle Themen" if hours == 0 else f"neu seit {hours} Stunden")
        + "</button>"
        for hours in NEW_FILTERS
    )
    legend = " · ".join(
        f"<span style='color:{color}'><b>{escape(text)}</b></span> {escape(meaning)}"
        for text, color, meaning in TREND_MARKS.values()
    )
    sections = "\n".join(
        SIDE_SECTION.format(key=key, title=escape(SIDES[key][0]), note=escape(SIDES[key][1]))
        for key in sides
    )
    columns = "\n".join(SIDE_COLUMN.format(key=key, title=escape(SIDES[key][0])) for key in sides)
    data = {"fenster": windows, "labels": LABELS}
    template = (Path(__file__).parent / "chart_template.html").read_text(encoding="utf-8")
    return (
        template.replace("{{PLOTLY_SRC}}", PLOTLY_SRC)
        .replace("{{STAND}}", escape(windows["24h"]["stand"]))
        .replace("{{WINDOW_BUTTONS}}", window_buttons + media_buttons)
        .replace("{{BUTTONS}}", buttons)
        .replace("{{NEW_BUTTONS}}", new_buttons)
        .replace("{{TREND_LEGEND}}", legend)
        .replace("{{SIDES}}", sections)
        .replace("{{COLUMNS}}", columns)
        .replace("{{SOURCE}}", escape(SOURCE))
        .replace("{{DATA}}", _json(data))
    )


def write_html(payload: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(payload), encoding="utf-8")
