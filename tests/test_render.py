import json
from datetime import UTC, datetime, timedelta

import pytest

from medienmonitor import render

NOW = datetime(2026, 11, 24, 12, 17, tzinfo=UTC)


def payload():
    article = {
        "quelle": "taz",
        "lager": "links",
        "spektrum": "links",
        "titel": "Haushalt </script><script>alert(1)</script>",
        "url": "javascript:alert(1)",
        "zeit": NOW.isoformat(),
    }
    return {
        "schema": 1,
        "stand": "2026-11-24T13:17+01:00",
        "fenster_stunden": 24,
        "gruppen": {"lager": ["links", "mitte", "rechts", "alternativ"], "spektrum": ["links"]},
        "artikel_je_gruppe": {"lager": {"links": 4, "alternativ": 2}, "spektrum": {"links": 6}},
        "artikel_gesamt": 1234,
        "artikel_zugeordnet": 6,
        "quellen_gesamt": 3,
        "medien": [
            {
                "name": "taz",
                "lager": "links",
                "spektrum": "links",
                "land": "DE",
                "domain": "https://taz.de",
                "artikel": 4,
                "neueste": [
                    {
                        "titel": "Wetter",
                        "url": "https://taz.de/w",
                        "zeit": NOW.isoformat(),
                        "thema": None,
                    }
                ],
            },
            {
                "name": "NIUS",
                "lager": "alternativ",
                "spektrum": "rechts",
                "land": "DE",
                "domain": "javascript:alert(1)",
                "artikel": 2,
            },
            {
                "name": "Welt",
                "lager": "rechts",
                "spektrum": "mitte-rechts",
                "land": "DE",
                "artikel": 0,
            },
        ],
        "themen": [
            {
                "id": "T1",
                "name": "Bundeshaushalt 2027",
                "beschreibung": "Etat.",
                "anzahl_gesamt": 3,
                "quellen": 2,
                "anzahl": {"lager": {"links": 2, "alternativ": 1}, "spektrum": {"links": 3}},
                "anzahl_medium": {"taz": 2, "NIUS": 1},
                "anteil_pct": {
                    "lager": {"links": 50.0, "mitte": 0.0, "rechts": 0.0, "alternativ": 50.0},
                    "spektrum": {"links": 50.0},
                },
                "artikel": [article],
            }
        ],
    }


def test_media_order_new_media_on_top_alphabetical():
    names = [m["name"] for m in render.media_order(payload()["medien"])]
    assert names == ["NIUS", "taz", "Welt"]
    media = [{"name": name, "lager": "mitte"} for name in ("Zeit", "Überblick", "ORF", "Bild")] + [
        {"name": "apolut", "lager": "alternativ"},
        {"name": "AUF1", "lager": "alternativ"},
    ]
    ordered = [m["name"] for m in render.media_order(media)]
    assert ordered == ["apolut", "AUF1", "Bild", "ORF", "Überblick", "Zeit"]


def test_figure_by_medium_counts_and_rows():
    figure = render.figure_by_medium(payload())
    trace = figure.data[0]
    rows = figure.layout.meta["kurz"]
    assert rows == ["Welt", "taz", "NIUS"]  # bottom-up: established first
    assert trace.z[rows.index("taz")][0] == 2
    assert trace.z[rows.index("NIUS")][0] == 1
    assert trace.z[rows.index("Welt")][0] == 0
    assert trace.text[rows.index("Welt")][0] == ""
    assert trace.customdata[rows.index("taz")][0][4:6] == ["T1", "taz"]
    assert figure.layout.meta["medien"] == ["Welt", "taz", "NIUS"]


def test_figure_by_medium_hover_titles_and_links():
    figure = render.figure_by_medium(payload())
    trace = figure.data[0]
    rows = figure.layout.meta["medien"]
    hover = trace.customdata[rows.index("taz")][0][6]
    assert "&lt;/script&gt;" in hover and "<script>" not in hover  # escaped headline
    assert "Klick" in trace.customdata[rows.index("Welt")][0][6]  # empty cell
    labels = figure.layout.yaxis.ticktext
    assert '<a href="https://taz.de" target="_blank"' in labels[rows.index("taz")]
    assert "<a " not in labels[rows.index("NIUS")]  # no javascript: link
    assert {a["text"] for a in figure.layout.annotations} == {"Alte Medien", "Neue Medien"}


def test_hover_titles_are_limited():
    articles = [{"titel": f"T{i}", "zeit": NOW.isoformat()} for i in range(15)]
    text = render.hover_titles(articles)
    assert text.count("<br>") == render.MAX_HOVER_TITLES
    assert text.startswith("Di 13:17 T0") and text.endswith("… und 3 weitere")


def test_figure_by_group_counts():
    trace = render.figure_by_group(payload(), "lager").data[0]
    assert list(trace.x) == ["links", "alternativ"]  # groups without headlines are left out
    assert list(trace.z[0]) == [2, 1]


def side(key: str) -> dict:
    """The payload of one side as publish.py builds it (only new or only old media)."""
    data = payload()
    new = key == "neu"
    data["nur_neue_medien"], data["nur_alte_medien"] = new, not new
    data["medien"] = [m for m in data["medien"] if (m["lager"] == "alternativ") == new]
    return data


def full_payload(today: bool = False) -> dict:
    full = payload()
    full["neu"], full["alt"] = side("neu"), side("alt")
    if today:
        for key in ("neu", "alt"):
            entry = side(key)
            entry["fenster"] = "heute"
            entry["themen"] = []
            full[f"heute_{key}"] = entry
    return full


def parsed(html: str) -> dict:
    return json.loads(html.split("const ALL = ", 1)[1].split(";\n", 1)[0])


def test_render_html_escapes_foreign_text():
    html = render.render_html(full_payload())
    assert "Stand: 24.11.2026, 13:17 Uhr" in html
    assert "<script>alert(1)" not in html  # headline cannot close the data script
    old = parsed(html)["fenster"]["24h"]["alt"]
    assert "1.234 Schlagzeilen aus 3 alten Medien" == old["umfang"]
    assert old["themen"]["T1"]["artikel"][0][3].startswith("Haushalt </script>")
    assert set(old["figures"]) == {"medium", "lager", "spektrum"}
    assert render.PLOTLY_SRC in html and "cdn" not in html
    assert old["medien"]["taz"] == {
        "domain": "https://taz.de",
        "neueste": [["Wetter", "https://taz.de/w", NOW.isoformat(), None]],
    }
    new = parsed(html)["fenster"]["24h"]["neu"]
    assert new["medien"]["NIUS"]["domain"] is None


def test_render_html_shows_new_and_old_media_apart():
    html = render.render_html(full_payload())
    data = parsed(html)["fenster"]["24h"]
    assert "lager" not in data["neu"]["figures"]  # one camp only
    assert "neuen Medien" in data["neu"]["umfang"]
    assert data["neu"]["figures"]["medium"]["layout"]["meta"]["medien"] == ["NIUS"]
    assert data["alt"]["figures"]["medium"]["layout"]["meta"]["medien"] == ["Welt", "taz"]
    assert not data["alt"]["figures"]["medium"]["layout"].get("annotations")  # own heading
    # new media first: chart, then list on the left
    assert html.index('<section class="seite" data-seite="neu">') < html.index(
        '<section class="seite" data-seite="alt">'
    )
    assert html.index('class="spalte" data-seite="neu"') < html.index(
        'class="spalte" data-seite="alt"'
    )
    for choice in ("alle", "neu", "alt"):
        assert f'data-medien="{choice}"' in html
    assert "Blasen" not in html and "TOP-Themen" not in html
    assert "eigene Themen" in html


def test_render_html_with_window_today():
    html = render.render_html(full_payload(today=True))
    data = parsed(html)["fenster"]
    assert set(data) == {"24h", "heute"} and set(data["heute"]) == {"stand", "neu", "alt"}
    assert "heute seit 0:00 Uhr" in data["heute"]["stand"]
    assert data["heute"]["alt"]["reihenfolge"] == []
    assert 'data-window="heute"' in html and 'data-window="24h" aria-pressed="true"' in html
    assert "data-window" not in render.render_html(full_payload())  # without "heute": no switch


def test_render_html_with_one_side_only():
    full = payload()
    full["alt"] = side("alt")
    html = render.render_html(full)
    assert 'data-seite="neu"' not in html and "data-medien" not in html
    with pytest.raises(ValueError):
        render.render_html(payload())


def trend_topic(first_hours_ago: float, last: int, before: int) -> dict:
    return {
        "name": "Bahnstreik",
        "trend": {
            "letzte_6h": last,
            "vorher_6h": before,
            "erste": (NOW - timedelta(hours=first_hours_ago)).isoformat(),
            "letzte": NOW.isoformat(),
        },
    }


@pytest.mark.parametrize(
    ("first", "last", "before", "expected"),
    [
        (2, 5, 0, "neu"),
        (30, 9, 4, "steigend"),
        (30, 4, 4, None),
        (30, 2, 6, "fallend"),
        (30, 0, 6, "ruhig"),
        (30, 2, 0, None),  # too few to call it rising
    ],
)
def test_trend_of(first, last, before, expected):
    assert render.trend_of(trend_topic(first, last, before), NOW) == expected
    assert render.trend_of({"name": "x"}, NOW) is None


def test_topic_label_and_hover_mark_the_trend():
    label = render.topic_label(trend_topic(2, 5, 0), NOW, 30)
    assert label.endswith(" Bahnstreik") and ">neu<" in label
    assert "letzte 6 Stunden: 5" in render.trend_text(trend_topic(2, 5, 0), NOW)
    assert render.topic_label({"name": "A <b>"}, NOW, 30) == "A &lt;b&gt;"
