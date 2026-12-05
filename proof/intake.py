import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass

from proof.artwork import RectMM, validate_artwork
from proof.margins import MarginsMM
from proof.paper import GrainAxis, PaperStock


@dataclass(frozen=True)
class ProofDraft:
    paper: str
    stock: PaperStock
    artwork: RectMM
    margins: MarginsMM


def connect(path) -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


@contextmanager
def transaction(db: sqlite3.Connection, *, write: bool = True):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def init_intake(db):
    db.execute('''CREATE TABLE IF NOT EXISTS proof_drafts (
        paper TEXT PRIMARY KEY, stock TEXT NOT NULL,
        artwork TEXT NOT NULL, margins TEXT NOT NULL
    )''')


def unpack_stock(data: dict) -> PaperStock:
    return PaperStock(data['width'], data['height'], GrainAxis(data['grain']))


def read_proof_draft(db, paper: str) -> ProofDraft:
    row = db.execute('SELECT * FROM proof_drafts WHERE paper = ?', (paper,)).fetchone()
    if row is None:
        raise KeyError('未知纸号')
    return ProofDraft(paper, unpack_stock(json.loads(row['stock'])),
                      RectMM(**json.loads(row['artwork'])),
                      MarginsMM(**json.loads(row['margins'])))


def register_proof(db, paper: str, stock: PaperStock, artwork: RectMM,
                   margins: MarginsMM, *, keep_existing: bool = False) -> ProofDraft:
    if not isinstance(paper, str) or not paper or paper != paper.strip() or len(paper) > 80:
        raise ValueError('纸号须为 1 至 80 个字符，首尾不能有空白')
    with transaction(db):
        existing = db.execute('SELECT 1 FROM proof_drafts WHERE paper = ?', (paper,)).fetchone()
        if existing:
            if keep_existing:
                return read_proof_draft(db, paper)
            raise ValueError('纸号已登记，请复核已有草稿')
        validate_artwork(artwork, RectMM(0, 0, stock.width, stock.height))
        db.execute('INSERT INTO proof_drafts VALUES (?, ?, ?, ?)',
                   (paper, json.dumps(asdict(stock)), json.dumps(asdict(artwork)),
                    json.dumps(asdict(margins))))
    return ProofDraft(paper, stock, artwork, margins)


def revise_proof_draft(db, paper: str, artwork: RectMM, margins: MarginsMM) -> ProofDraft:
    with transaction(db):
        draft = read_proof_draft(db, paper)
        validate_artwork(artwork, RectMM(0, 0, draft.stock.width, draft.stock.height))
        db.execute('UPDATE proof_drafts SET artwork = ?, margins = ? WHERE paper = ?',
                   (json.dumps(asdict(artwork)), json.dumps(asdict(margins)), paper))
        return ProofDraft(paper, draft.stock, artwork, margins)
