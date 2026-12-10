"""The shelf maintains immutable snapshots and separately recorded picklists."""
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS mount (
    case_name TEXT PRIMARY KEY,
    manifest BLOB NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS exposure (
    case_name TEXT NOT NULL REFERENCES mount (case_name),
    tile TEXT NOT NULL,
    evidence BLOB NOT NULL,
    PRIMARY KEY (case_name, tile)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tape (
    case_name TEXT NOT NULL REFERENCES mount (case_name),
    serial TEXT NOT NULL,
    frame BLOB NOT NULL,
    PRIMARY KEY (case_name, serial)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS picklist (
    case_name TEXT NOT NULL,
    serial TEXT NOT NULL,
    desk TEXT NOT NULL,
    result BLOB NOT NULL,
    PRIMARY KEY (case_name, serial, desk),
    FOREIGN KEY (case_name, serial) REFERENCES tape (case_name, serial)
) WITHOUT ROWID;
"""


@dataclass(frozen=True, slots=True)
class ShelfLocation:
    root: Path

    @property
    def database(self):
        return self.root / "mounts.sqlite3"

    @contextmanager
    def connection(self, write=False):
        db = sqlite3.connect(self.database, isolation_level=None, timeout=7)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def prepare(self):
        self.root.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.database, isolation_level=None, timeout=7)
        try:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)
        finally:
            db.close()
