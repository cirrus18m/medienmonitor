"""Ist der YouTube-Abruf fällig (letzter erfolgreicher Abruf vor rund 3 Stunden)?

uv run scripts/youtube_due.py daten/youtube-abruf.json            # gibt true/false aus
uv run scripts/youtube_due.py daten/youtube-abruf.json --erfolg   # Zeitpunkt merken
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

from medienmonitor import youtube_schedule


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("datei", type=Path)
    parser.add_argument("--erfolg", action="store_true", help="Abruf als erfolgreich merken")
    args = parser.parse_args()
    now = datetime.now(UTC)
    if args.erfolg:
        youtube_schedule.mark_success(args.datei, now)
    else:
        print("true" if youtube_schedule.is_due(args.datei, now) else "false")


if __name__ == "__main__":
    main()
