"""Databases made by earlier versions must keep working: new papers must still save."""
import logging
import sqlite3

from priorscope.db import make_engine, make_sessionmaker
from priorscope.pipeline.novelty import upsert_paper
from priorscope.sources.base import PaperRec

# The papers table as an earlier version created it (venue NOT NULL, no default).
OLD_PAPERS = """CREATE TABLE papers (
    id INTEGER NOT NULL, "key" VARCHAR(300) NOT NULL, source VARCHAR(32) NOT NULL,
    external_id VARCHAR(200) NOT NULL, doi VARCHAR(200) NOT NULL, arxiv_id VARCHAR(64) NOT NULL,
    title TEXT NOT NULL, authors JSON NOT NULL, year INTEGER, abstract TEXT NOT NULL, url TEXT NOT NULL,
    pdf_url TEXT NOT NULL, citations INTEGER, venue VARCHAR(300) NOT NULL, full_text TEXT NOT NULL,
    fetched_at DATETIME NOT NULL, PRIMARY KEY (id), UNIQUE ("key"))"""


def test_paper_saves_in_a_database_with_the_old_venue_column(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as c:
        c.execute(OLD_PAPERS)
    sm = make_sessionmaker(make_engine(path))
    with sm() as db:
        p = upsert_paper(db, PaperRec(source="arxiv", title="Small Object Detection for Birds", arxiv_id="2511.22310"))
        db.commit()
        assert p.id and p.venue == ""


def test_unknown_required_column_is_reported_at_startup(tmp_path, caplog):
    path = tmp_path / "odd.db"
    with sqlite3.connect(path) as c:
        c.execute(OLD_PAPERS.replace("venue VARCHAR(300) NOT NULL,", "venue VARCHAR(300) NOT NULL, shelf TEXT NOT NULL,"))
    with caplog.at_level(logging.WARNING, logger="priorscope.db"):
        make_engine(path)
    assert "papers.shelf" in caplog.text and "venue" not in caplog.text
