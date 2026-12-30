"""Build the self-contained Polminer page, ``site/index.html``."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
from coalition import build_coalition
from parliament import build_parliament

from polminer.data_layer import DEFAULT_DATABASE

TEMPLATE = Path(__file__).with_name("template.html")
OUTPUT = Path(__file__).with_name("index.html")
EXAMPLE = ("IwonaMichalek", "Jaroslaw_Gowin")


def main() -> None:
    if not DEFAULT_DATABASE.is_file():
        raise FileNotFoundError(f"Database missing: {DEFAULT_DATABASE}; run `polminer-data build` first")
    with duckdb.connect(str(DEFAULT_DATABASE), read_only=True) as connection:
        payload = {
            "parliament": build_parliament(connection, EXAMPLE),
            "coalition": build_coalition(connection),
        }
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    OUTPUT.write_text(TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", data), encoding="utf-8")
    parliament, silence = payload["parliament"], payload["coalition"]["silence"]
    print(f"Wrote {OUTPUT} ({OUTPUT.stat().st_size:,} bytes)")
    print(f"Parliament: {len(parliament['nodes'])} MPs, {parliament['interactions']:,} interactions, "
          f"party match {parliament['party_match']}")
    print(f"Coalition: silent since {silence['last_partner_retweet']}, {silence['after']} partner retweets after")


if __name__ == "__main__":
    main()
