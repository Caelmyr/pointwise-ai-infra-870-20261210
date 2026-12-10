from contextlib import contextmanager
from pathlib import Path
import sqlite3


DDL = '''
CREATE TABLE IF NOT EXISTS program(
    name TEXT PRIMARY KEY,
    config TEXT NOT NULL,
    evidence INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS evidence(
    program TEXT NOT NULL REFERENCES program(name),
    ordinal INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('pulse','anchor')),
    label TEXT NOT NULL,
    digest TEXT NOT NULL,
    document TEXT NOT NULL,
    PRIMARY KEY(program,ordinal),
    UNIQUE(program,kind,label)
);
CREATE TABLE IF NOT EXISTS authorization(
    program TEXT NOT NULL REFERENCES program(name),
    session TEXT NOT NULL,
    evidence INTEGER NOT NULL,
    document TEXT NOT NULL,
    PRIMARY KEY(program,session)
);
CREATE TABLE IF NOT EXISTS review_hold(
    program TEXT NOT NULL,
    session TEXT NOT NULL,
    reason TEXT NOT NULL,
    evidence INTEGER NOT NULL,
    PRIMARY KEY(program,session),
    FOREIGN KEY(program,session) REFERENCES authorization(program,session)
);
CREATE TABLE IF NOT EXISTS statement(
    program TEXT NOT NULL,
    session TEXT NOT NULL,
    receipt TEXT NOT NULL,
    evidence INTEGER NOT NULL,
    document TEXT NOT NULL,
    PRIMARY KEY(program,session),
    UNIQUE(program,receipt),
    FOREIGN KEY(program,session) REFERENCES authorization(program,session)
);
'''


class Storage:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.session('bootstrap') as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript(DDL)

    @contextmanager
    def session(self, mode):
        db = sqlite3.connect(self.path,isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            if mode != 'bootstrap':
                db.execute('BEGIN IMMEDIATE' if mode=='write' else 'BEGIN')
            yield db
            if db.in_transaction:
                db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()


def exists(row, description):
    if row is None:
        raise ValueError(f'unknown {description}')
    return row
