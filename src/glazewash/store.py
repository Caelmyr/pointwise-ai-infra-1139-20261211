"""Exact wire values and the print room's SQLite ledger."""
from contextlib import contextmanager
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3


class Rejected(ValueError):
    pass


def key(raw):
    if not isinstance(raw,str) or not re.fullmatch('[a-z0-9][a-z0-9-]{0,35}',raw):
        raise Rejected('invalid workroom label')
    return raw


def verify_fields(raw,*names):
    if not isinstance(raw,dict) or set(raw)!=set(names):
        raise Rejected('expected exactly: '+', '.join(names))


def number(raw):
    if type(raw) is int and abs(raw)<=100000:
        return Fraction(raw)
    if isinstance(raw,str) and re.fullmatch(r'-?[0-9]{1,12}(/[1-9][0-9]{0,6})?',raw):
        result = Fraction(raw)
        if abs(result)<=100000:
            return result
    raise Rejected('expected a bounded rational measurement')


def width(raw):
    value = number(raw)
    if value<0:
        raise Rejected('width cannot be negative')
    return value


def sequence(raw, top=2000):
    if not isinstance(raw,list) or len(raw)>top:
        raise Rejected('expected bounded list')
    return raw


def wire(raw):
    return json.dumps(raw,ensure_ascii=False,sort_keys=True,separators=(',',':'))


def tag(raw):
    return sha256(wire(raw).encode()).hexdigest()


def read(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (ValueError,OSError) as err:
        raise Rejected('could not read an input form') from err


SCHEMA = '''
CREATE TABLE IF NOT EXISTS forms(id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS logs(form TEXT NOT NULL, delivery TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(form,delivery));
CREATE TABLE IF NOT EXISTS orders(form TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS paper(form TEXT PRIMARY KEY, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ledger(seq INTEGER PRIMARY KEY, form TEXT NOT NULL, ticket TEXT NOT NULL, action TEXT NOT NULL,
 result TEXT NOT NULL, UNIQUE(form,ticket));
PRAGMA user_version=1;
'''


class Ledger:
    def __init__(self, root):
        self.file = Path(root)/'glaze.sqlite'

    @contextmanager
    def transaction(self, write=False):
        self.file.parent.mkdir(parents=True,exist_ok=True)
        db = sqlite3.connect(self.file,timeout=5)
        try:
            if db.execute('PRAGMA user_version').fetchone()[0]==0:
                db.executescript(SCHEMA)
            if write:
                db.execute('BEGIN IMMEDIATE')
            with db:
                yield db
        finally:
            db.close()


def stored(db, kind, form):
    query = {'forms':'SELECT body FROM forms WHERE id=?','orders':'SELECT body FROM orders WHERE form=?'}[kind]
    row = db.execute(query,(key(form),)).fetchone()
    if row is None:
        raise Rejected('unknown '+kind[:-1])
    return json.loads(row[0])
