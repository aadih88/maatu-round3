"""Offline import of attributed Kannada text; public evidence never grants media access."""
import argparse
import csv
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path

SEED=Path(__file__).with_name("public_lexicon.tsv")


def initialize(cx):
    cx.execute("""CREATE TABLE IF NOT EXISTS public_lexicon(id TEXT PRIMARY KEY,text TEXT,lookup TEXT,
                   gloss TEXT,url TEXT,license TEXT,attribution TEXT)""")


def bootstrap(runtime):
    with closing(sqlite3.connect(runtime/"review.sqlite3")) as cx,cx:
        initialize(cx)
    try:
        ingest(runtime)
    except (OSError,ValueError,KeyError,csv.Error):
        import logging
        logging.getLogger(__name__).warning("Bundled public text unavailable; continuing with local contributions.")


def ingest(runtime, path=SEED):
    if path.stat().st_size>8_000_000:
        raise ValueError("Split large imports into files below 8 MB.")
    with path.open(encoding="utf-8-sig",newline="") as src, closing(sqlite3.connect(runtime/"review.sqlite3")) as cx,cx:
        initialize(cx)
        for row in csv.DictReader(src,delimiter="\t"):
            values=[row[k] for k in ("source_id","text","gloss","url","license","attribution")]
            if any(not v or len(v)>600 for v in values) or row["license"] not in ("CC0-1.0","CC-BY-2.0-FR","CC-BY-4.0") or not row["url"].startswith("https://"):
                raise ValueError("Missing provenance or unsupported license in TSV.")
            if values[0].startswith("tatoeba:"):
                import re
                if not re.fullmatch(r"tatoeba:[0-9]+:[0-9]+",values[0]):
                    raise ValueError("Tatoeba pairs require both source IDs.")
            values.insert(2,unicodedata.normalize("NFC",row["text"]).strip().casefold())
            cx.execute("INSERT INTO public_lexicon VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET text=excluded.text,lookup=excluded.lookup,gloss=excluded.gloss,url=excluded.url,license=excluded.license,attribution=excluded.attribution",values)


def rows(runtime):
    with closing(sqlite3.connect(runtime/"review.sqlite3")) as cx:
        cx.row_factory=sqlite3.Row
        return [dict(r) for r in cx.execute("SELECT * FROM public_lexicon ORDER BY id")]


if __name__=="__main__":
    from app.local import runtime_dir,single_writer
    parser=argparse.ArgumentParser()
    parser.add_argument("runtime",type=Path)
    parser.add_argument("tsv",type=Path)
    parser.add_argument("--public",action="store_true",required=True,help="Confirm every row is cleared for public display.")
    args=parser.parse_args()
    runtime=runtime_dir(args.runtime)
    with single_writer(runtime):
        ingest(runtime,args.tsv)
        print(len(rows(runtime)),"source-backed public entries")
