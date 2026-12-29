"""Build youtube.html (scatter "Aufrufe über Tage online", bars for the first day, and top
list, per language) and
kanaele.html (overview of the channels) from youtube.json.

Like grafik.html (render.py) both are embedded by deutschlandmonitor.info (iframe, same
domain) and load nothing from YouTube/Google: no embedded videos, no thumbnails.
plotly.min.js comes from the same server. Titles come from foreign channels and are set
only via textContent (youtube.html) or escaped (kanaele.html); links only to
https://www.youtube.com.
"""

from __future__ import annotations

from datetime import datetime
from html import escape
from pathlib import Path

import plotly.graph_objects as go

from medienmonitor.render import PLOTLY_SRC, _json, _layout
from medienmonitor.youtube import ALL_THEMES, CODE_LENGTH, PAGES_PER_CHANNEL, THEMES, TOP_N

# Groups: color AND symbol differ (readable without colors), colors of deutschlandmonitor.
GROUPS = (
    # key, label, color, symbol
    ("medienhaus", "Staatliche und private Medienhäuser", "#0077BB", "circle"),
    ("unabhaengig", "Unabhängige Kanäle, Organisationen und neue Medien", "#EE7733", "diamond"),
)
MEDIA_HOUSES = ("oeffentlich", "privat")  # values of "art" in youtube.yaml
VIEWS = (("de", "Deutsch"), ("en", "Englisch"), ("alle", "Deutsch & Englisch"))
# sort keys: key in youtube.json, button, axis title, hint over the chart
METRICS = (
    (
        "aufrufe",
        "Aufrufe",
        "Aufrufe",
        "Die {n} meistgesehenen Videos der letzten Tage. Ältere Videos hatten mehr Zeit, "
        "Aufrufe zu sammeln; vergleichbarer sind die Aufrufe je Tag.",
    ),
    (
        "aufrufe_je_tag",
        "Aufrufe je Tag",
        "Aufrufe je Tag",
        "Die {n} Videos der letzten Tage mit den meisten Aufrufen je Tag online.",
    ),
    (
        "aufrufe_erster_tag",
        "Aufrufe am ersten Tag",
        "Aufrufe am ersten Tag",
        "Die {n} Videos der letzten Tage mit den meisten Aufrufen in den ersten 24 Stunden. "
        "Den Wert gibt YouTube nicht an: Er wird aus den Abfragen alle 3 Stunden geschätzt "
        "und fehlt bei Videos, die bei der ersten Abfrage schon älter als einen Tag waren.",
    ),
)
BAR_METRICS = ("aufrufe_erster_tag",)  # bars instead of the scatter over days online
BAR_HEIGHT = 22  # px per video
NAME_LENGTH = 24  # characters of a channel name at the bars
LANGUAGE_LABELS = {"de": "Deutsch", "en": "Englisch", "mehrsprachig": "mehrsprachig"}
ART_LABELS = {
    "oeffentlich": "öffentlich-rechtlich",
    "privat": "privat",
    "unabhaengig": "unabhängig",
    "organisation": "Organisation",
}
SPECTRUM_LABELS = {
    "links": "links",
    "mitte-links": "Mitte-links",
    "mitte": "Mitte",
    "mitte-rechts": "Mitte-rechts",
    "rechts": "rechts",
    "unklar": "–",
}
TICKS = [m * 10**e for e in range(1, 9) for m in (1, 2, 5)]
SOURCE = (
    "Quelle: YouTube Data API (Aufrufe und Abonnenten zum Stand); Auswahl der Kanäle und "
    "Einordnung: eigene Einschätzung"
)


def group(entry: dict) -> str:
    """Group of a video or channel: media houses unless the channel is a new medium."""
    if entry["art"] in MEDIA_HOUSES and entry["lager"] != "alternativ":
        return "medienhaus"
    return "unabhaengig"


def duration_text(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    minutes = rest // 60
    return f"{hours}:{minutes:02d} h" if hours else f"{minutes} min"


def number(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def first_day_text(value: int | None) -> str:
    return "–" if value is None else number(value)


def subscribers_text(value: int | None) -> str:
    """German short form: 396.000, 2,14 Mio.; empty if hidden."""
    if value is None:
        return ""
    if value >= 1_000_000:
        return f"{value / 1_000_000:.3g}".replace(".", ",") + " Mio."
    return number(value)


HOVER = (
    "<b>%{customdata[0]}. %{customdata[1]}</b><br>%{customdata[2]} "
    "(%{customdata[6]} Abonnenten) · %{customdata[3]}<br>%{customdata[4]} "
    "Aufrufe, %{customdata[5]} je Tag, %{customdata[7]} am ersten Tag"
    "<extra></extra>"
)


def _customdata(videos: list[dict]) -> list[list]:
    return [
        [
            v["rang"],
            v["titel"],
            v["kanal"],
            duration_text(v["dauer_s"]),
            number(v["aufrufe"]),
            number(v["aufrufe_je_tag"]),
            subscribers_text(v["abonnenten"]) or "verborgen",
            first_day_text(v["aufrufe_erster_tag"]),
        ]
        for v in videos
    ]


def bar_figure(videos: list[dict], metric: str, title: str):
    """One horizontal bar per video, rank 1 on top. For the first day the days online say
    nothing; the axis is linear from 0 so that the lengths can be compared."""
    fig = go.Figure()
    for key, label, color, _ in GROUPS:
        chosen = [v for v in videos if group(v) == key]
        if not chosen:
            continue
        fig.add_trace(
            go.Bar(
                name=label,
                orientation="h",
                x=[v[metric] for v in chosen],
                y=[v["rang"] for v in chosen],
                width=0.75,
                text=[number(v[metric]) for v in chosen],
                textposition="outside",
                textfont={"size": 11},
                cliponaxis=False,
                # hatching: groups differ without colors, too
                marker={
                    "color": color,
                    "pattern": {
                        "shape": "" if key == "medienhaus" else "/",
                        "fgcolor": "#FFFFFF",
                        "size": 6,
                        "solidity": 0.15,
                    },
                },
                customdata=_customdata(chosen),
                hovertemplate=HOVER,
            )
        )
    count = len(videos)
    fig.update_layout(
        **_layout(
            110 + BAR_HEIGHT * count,
            barmode="overlay",
            legend={"orientation": "h", "x": 0, "y": 1, "yanchor": "bottom"},
            xaxis={
                "title": {"text": title},
                "range": [0, 1.2 * max((v[metric] for v in videos), default=1)],
                "tickformat": ",d",
                "nticks": 5,
                "fixedrange": True,
                "automargin": True,
            },
            yaxis={
                "range": [count + 0.5, 0.5],
                "tickvals": [v["rang"] for v in videos],
                "ticktext": [f"{escape(_short(v['kanal']))}  {v['rang']}" for v in videos],
                "showgrid": False,
                "fixedrange": True,
                "automargin": True,
            },
        )
    )
    return fig


def _short(name: str) -> str:
    return name if len(name) <= NAME_LENGTH else name[: NAME_LENGTH - 1].rstrip(" (") + "…"


def figure(videos: list[dict], days: int, metric: str = "aufrufe", title: str = "Aufrufe"):
    if metric in BAR_METRICS:
        return bar_figure(videos, metric, title)
    fig = go.Figure()
    for key, label, color, symbol in GROUPS:
        chosen = [v for v in videos if group(v) == key]
        if not chosen:
            continue
        fig.add_trace(
            go.Scatter(
                name=label,
                x=[v["tage_online"] for v in chosen],
                y=[v[metric] for v in chosen],
                mode="markers+text",
                text=[str(v["rang"]) for v in chosen],
                textposition="middle right",
                textfont={"size": 10, "color": "#555555"},
                marker={
                    "color": color,
                    "symbol": symbol,
                    "size": 11,
                    "line": {"color": "#FFFFFF", "width": 1},
                },
                customdata=_customdata(chosen),
                hovertemplate=HOVER,
            )
        )
    fig.update_layout(
        **_layout(
            480,
            margin={"l": 10, "r": 10, "t": 10, "b": 10},
            legend={"orientation": "h", "x": 0, "y": 1.02, "yanchor": "bottom"},
            xaxis={
                "title": {"text": "Tage online"},
                "range": [-0.2, days + 0.2],
                "dtick": 1,
                "fixedrange": True,
                "automargin": True,
            },
            yaxis={
                "title": {"text": f"{title} (logarithmisch)"},
                "type": "log",
                # 1-2-5 steps, labels in German format (10.000, 20.000, 50.000 …)
                "tickvals": TICKS,
                "ticktext": [number(t) for t in TICKS],
                "fixedrange": True,
                "automargin": True,
            },
        )
    )
    return fig


def _rows(videos: list[dict]) -> list[list]:
    return [
        [
            v["rang"],
            group(v),
            v["kanal"],
            v["titel"],
            v["url"],
            duration_text(v["dauer_s"]),
            number(v["aufrufe"]),
            f"{v['tage_online']:.1f}".replace(".", ","),
            number(v["aufrufe_je_tag"]),
            subscribers_text(v["abonnenten"]),
            v["sprache"].upper(),
            first_day_text(v["aufrufe_erster_tag"]),
        ]
        for v in videos
    ]


def theme_choices(available) -> list[tuple[str, str]]:
    """Buttons of the topic filter: "Alle Themen" and each label that has data."""
    return [(ALL_THEMES, "Alle Themen")] + [(t, t) for t in THEMES if t in available]


def _stand(payload: dict) -> str:
    stand = datetime.fromisoformat(payload["stand"])
    return f"Stand: {stand:%d.%m.%Y, %H:%M} Uhr"


def render_html(payload: dict) -> str:
    days = payload["fenster_tage"]
    by_theme = {ALL_THEMES: payload["listen"], **payload.get("listen_themen", {})}
    views = {}
    for key, _ in VIEWS:
        stand = (
            f"{_stand(payload)} · letzte {days} Tage · "
            f"{number(payload['gezaehlt_je_liste'][key])} Videos länger als "
            f"{payload['mindestdauer_min']} Minuten"
        )
        views[key] = {}
        for theme, lists in by_theme.items():
            label = "" if theme == ALL_THEMES else f" Nur Kanäle mit dem Thema {theme}."
            views[key][theme] = {
                metric: {
                    "figure": figure(lists[key][metric], days, metric, title).to_plotly_json(),
                    "rows": _rows(lists[key][metric]),
                    "stand": stand,
                    "hinweis": hint.format(n=len(lists[key][metric]) or TOP_N)
                    + label
                    + f" Nur Videos länger als {payload['mindestdauer_min']} Minuten, ohne "
                    "Livestreams und regelmäßige Nachrichtensendungen.",
                }
                for metric, _, title, hint in METRICS
            }
    theme_buttons = "".join(
        f'<button type="button" data-theme="{escape(key)}">{escape(label)}</button>'
        for key, label in theme_choices(by_theme)
    )
    language_buttons = "".join(
        f'<button type="button" data-view="{key}">{escape(label)}</button>' for key, label in VIEWS
    )
    metric_buttons = "".join(
        f'<button type="button" data-metric="{key}">{escape(label)}</button>'
        for key, label, _, _ in METRICS
    )
    data = {
        "views": views,
        "groups": {key: label for key, label, _, _ in GROUPS},
        "metrics": [key for key, _, _, _ in METRICS],
    }
    template = (Path(__file__).parent / "youtube_template.html").read_text(encoding="utf-8")
    return (
        template.replace("{{PLOTLY_SRC}}", PLOTLY_SRC)
        .replace("{{BUTTONS}}", language_buttons)
        .replace("{{METRIC_BUTTONS}}", metric_buttons)
        .replace("{{THEME_BUTTONS}}", theme_buttons)
        .replace("{{SOURCE}}", escape(SOURCE))
        .replace("{{DATA}}", _json(data))
    )


SORTS = (("relativ", "Wachstum relativ"), ("absolut", "Wachstum absolut"), ("name", "Alphabetisch"))


def change_text(change: dict) -> tuple[str, str]:
    """Absolute and relative change of subscribers as German text; empty if unknown."""
    if change.get("absolut") is None:
        return "", ""
    absolute = change["absolut"]
    sign = "+" if absolute > 0 else ("−" if absolute < 0 else "±")
    relative = change.get("relativ_pct")
    relative_text = (
        ""
        if relative is None
        else f"{sign}{abs(relative):.1f} %".replace(".", ",")
        if absolute
        else "± 0 %"
    )
    return f"{sign}{number(abs(absolute))}" if absolute else "± 0", relative_text


def sort_channels(channels: list[dict], key: str = "relativ") -> list[dict]:
    """Channels by growth (unknown at the end) or by name."""
    if key == "name":
        return sorted(channels, key=lambda c: c["name"].casefold())
    field = "relativ_pct" if key == "relativ" else "absolut"

    def value(channel: dict) -> tuple:
        number_ = (channel.get("abo_veraenderung") or {}).get(field)
        return (number_ is None, -(number_ or 0), channel["name"].casefold())

    return sorted(channels, key=value)


def _channel_table(channels: list[dict], both: bool) -> str:
    rows = []
    for c in sort_channels(channels):
        change = c.get("abo_veraenderung") or {}
        absolute, relative = change_text(change)
        since = change.get("seit")
        title = f' title="seit {datetime.fromisoformat(since):%d.%m.%Y}"' if since else ""
        raw = {
            key: "" if change.get(field) is None else change[field]
            for key, field in (("absolut", "absolut"), ("relativ", "relativ_pct"))
        }
        themes = c.get("themen") or []
        data = (
            f' data-name="{escape(c["name"].casefold())}"'
            f' data-absolut="{raw["absolut"]}" data-relativ="{raw["relativ"]}"'
            f' data-themen="{escape("|".join(themes))}"'
        )
        handle = f' <span class="grau">{escape(c["handle"])}</span>' if c["handle"] else ""
        language = c["sprache"].upper() if c["sprache"] in ("de", "en") else "mehrspr."
        tag = f' <span class="grau">{escape(language)}</span>' if both else ""
        kind = "Neue Medien" if c["lager"] == "alternativ" else ART_LABELS.get(c["art"], c["art"])
        rows.append(
            f"<tr{data}>"
            f'<td><input type="checkbox" value="{escape(c["code"])}" '
            f'aria-label="{escape(c["name"])} auswählen"></td>'
            f'<td><a href="{escape(c["url"])}" target="_blank" '
            f'rel="noopener nofollow noreferrer">{escape(c["name"])}</a>{handle}{tag}</td>'
            f"<td>{escape(c['land'])}</td>"
            f"<td>{escape(kind)}</td>"
            f"<td>{escape(SPECTRUM_LABELS.get(c['spektrum'], c['spektrum']))}</td>"
            f"<td>{escape(', '.join(themes)) or '–'}</td>"
            f'<td class="zahl">{subscribers_text(c["abonnenten"])}</td>'
            f'<td class="zahl"{title}>{absolute}</td>'
            f'<td class="zahl"{title}>{relative}</td>'
            f'<td class="zahl">{c["videos"]}</td>'
            f'<td class="zahl">{c["gezaehlt"]}</td>'
            "</tr>"
        )
    return (
        '<div class="scroll"><table><thead><tr><th>Wahl</th><th>Kanal</th><th>Land</th><th>Art</th>'
        '<th>Spektrum</th><th>Themen</th><th class="zahl">Abonnenten</th>'
        '<th class="zahl">Veränderung</th><th class="zahl">in %</th>'
        '<th class="zahl">Videos</th>'
        '<th class="zahl">davon gezählt</th></tr></thead><tbody>'
        + "".join(rows)
        + "</tbody></table></div>"
    )


def _in_view(channel: dict, view: str) -> bool:
    """Multilingual channels appear in every view: their videos count by video language."""
    return view == "alle" or channel["sprache"] in (view, "mehrsprachig")


def _selection_data(payload: dict) -> dict:
    """Data of the personal selection (kanaele.html): channels by code and all videos as
    short lists [code, id, title, time, seconds, views, live], newest first."""
    return {
        "code": CODE_LENGTH,
        "lang_s": payload["mindestdauer_min"] * 60,
        "kanaele": {c["code"]: c["name"] for c in payload["kanaele"]},
        "videos": [
            [
                v["code"],
                v["video_id"],
                v["titel"],
                v["veroeffentlicht"],
                v["dauer_s"],
                v["aufrufe"],
                int(v["live"]),
            ]
            for v in payload["alle_videos"]
        ],
    }


def render_channels_html(payload: dict) -> str:
    views = []
    for view, _ in VIEWS:
        in_view = [c for c in payload["kanaele"] if _in_view(c, view)]
        sections = []
        for key, label, _, _ in GROUPS:
            chosen = [c for c in in_view if group(c) == key]
            if chosen:
                sections.append(
                    f'<h2><span class="zeichen {key}"></span>{escape(label)} '
                    f'(<span class="anzahl">{len(chosen)}</span>)</h2>'
                    + _channel_table(chosen, view == "alle")
                )
        hidden = "" if view == VIEWS[0][0] else " hidden"
        views.append(
            f'<div class="ansicht" data-view="{view}"{hidden}>'
            f'<p><span class="anzahl-gesamt">{len(in_view)}</span> Kanäle</p>'
            + "\n".join(sections)
            + "</div>"
        )
    buttons = "".join(
        f'<button type="button" data-view="{key}" aria-pressed="{str(i == 0).lower()}">'
        f"{escape(label)}</button>"
        for i, (key, label) in enumerate(VIEWS)
    )
    since = sorted(
        {(c.get("abo_veraenderung") or {}).get("seit") for c in payload["kanaele"]} - {None}
    )
    change_note = (
        f" „Veränderung“ der Abonnenten seit {datetime.fromisoformat(since[0]):%d.%m.%Y} "
        f"(gespeichert werden höchstens {payload.get('abo_tage', 21)} Tage); YouTube rundet "
        "Abonnentenzahlen auf drei Stellen, kleine Veränderungen erscheinen erst nach "
        "einiger Zeit."
        if since
        else " Die Veränderung der Abonnenten erscheint ab dem zweiten Tag der Erfassung."
    )
    sort_buttons = "".join(
        f'<button type="button" data-sort="{key}" aria-pressed="{str(i == 0).lower()}">'
        f"{escape(label)}</button>"
        for i, (key, label) in enumerate(SORTS)
    )
    numbers = (
        f"{_stand(payload)} · „Videos“: veröffentlicht in den letzten "
        f"{payload['fenster_tage']} Tagen; „davon gezählt“: länger als "
        f"{payload['mindestdauer_min']} Minuten, ohne Livestreams und Nachrichtensendungen. "
        "Mehrsprachige Kanäle stehen in jeder Auswahl." + change_note
    )
    theme_buttons = "".join(
        f'<button type="button" data-thema="{escape(theme)}" aria-pressed="false">'
        f"{escape(theme)}</button>"
        for theme in THEMES
    )
    template = (Path(__file__).parent / "kanaele_template.html").read_text(encoding="utf-8")
    return (
        template.replace("{{STAND}}", escape(numbers))
        .replace("{{STAND_KURZ}}", escape(_stand(payload)))
        .replace("{{TAGE}}", str(payload["fenster_tage"]))
        .replace("{{MINUTEN}}", str(payload["mindestdauer_min"]))
        .replace("{{HOECHSTENS}}", str(PAGES_PER_CHANNEL * 50))
        .replace("{{THEME_BUTTONS}}", theme_buttons)
        .replace("{{BUTTONS}}", buttons)
        .replace("{{SORT_BUTTONS}}", sort_buttons)
        .replace("{{SECTIONS}}", "\n".join(views))
        .replace("{{SOURCE}}", escape(SOURCE))
        # last: titles come from foreign channels and must not be searched for {{…}}
        .replace("{{DATA}}", _json(_selection_data(payload)))
    )


def write_html(payload: dict, directory: Path) -> None:
    """youtube.html and kanaele.html in ``directory``."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "youtube.html").write_text(render_html(payload), encoding="utf-8")
    (directory / "kanaele.html").write_text(render_channels_html(payload), encoding="utf-8")
