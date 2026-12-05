import json
from dataclasses import dataclass

from proof.artwork import RectMM
from proof.intake import transaction
from proof.revisions import read_frozen_proof


@dataclass(frozen=True)
class BenchPiece:
    id: int
    paper: str
    proof_id: int
    parent_id: int | None
    bounds: RectMM
    state: str


def init_pieces(db):
    db.execute('''CREATE TABLE IF NOT EXISTS pieces (
        id INTEGER PRIMARY KEY, paper TEXT NOT NULL REFERENCES proof_drafts(paper),
        proof_id INTEGER NOT NULL REFERENCES frozen_proofs(id),
        parent_id INTEGER REFERENCES pieces(id), bounds TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('on_bench', 'split', 'picked'))
    )''')
    db.execute('CREATE UNIQUE INDEX IF NOT EXISTS unique_root ON pieces (paper) WHERE parent_id IS NULL')
    db.execute('CREATE INDEX IF NOT EXISTS piece_parent ON pieces (parent_id)')


def _decode(row) -> BenchPiece:
    return BenchPiece(row['id'], row['paper'], row['proof_id'], row['parent_id'],
                      RectMM(*json.loads(row['bounds'])), row['state'])


def _create_piece(db, paper, proof_id, parent_id, bounds) -> BenchPiece:
    cursor = db.execute('''INSERT INTO pieces (paper, proof_id, parent_id, bounds, state)
        VALUES (?, ?, ?, ?, 'on_bench')''', (paper, proof_id, parent_id, json.dumps(bounds.as_list())))
    return BenchPiece(cursor.lastrowid, paper, proof_id, parent_id, bounds, 'on_bench')


def materialize_root(db, proof_id: int) -> BenchPiece:
    with transaction(db):
        proof = read_frozen_proof(db, proof_id)
        existing = db.execute('SELECT * FROM pieces WHERE paper = ? AND parent_id IS NULL',
                              (proof.paper,)).fetchone()
        if existing is not None:
            return _decode(existing)
        return _create_piece(db, proof.paper, proof.id, None,
                             RectMM(0, 0, proof.stock.width, proof.stock.height))


def read_piece(db, piece_id: int) -> BenchPiece:
    row = db.execute('SELECT * FROM pieces WHERE id = ?', (piece_id,)).fetchone()
    if row is None:
        raise KeyError('未知纸片')
    return _decode(row)


def _position(piece: BenchPiece):
    return (piece.bounds.top, piece.bounds.left, piece.id)


def list_on_bench(db, paper: str) -> list[BenchPiece]:
    rows = db.execute("SELECT * FROM pieces WHERE paper = ? AND state = 'on_bench'", (paper,))
    return sorted(map(_decode, rows), key=_position)


def list_on_bench_descendants(db, piece_id: int) -> list[BenchPiece]:
    rows = db.execute('''WITH RECURSIVE descendants(id) AS (
        SELECT id FROM pieces WHERE parent_id = ?
        UNION ALL
        SELECT p.id FROM pieces p JOIN descendants d ON p.parent_id = d.id
    ) SELECT p.* FROM pieces p JOIN descendants d ON p.id = d.id
      WHERE p.state = 'on_bench' ''', (piece_id,))
    return sorted(map(_decode, rows), key=_position)


def list_current_pieces(db) -> list[BenchPiece]:
    rows = db.execute("SELECT * FROM pieces WHERE state <> 'split'")
    return sorted(map(_decode, rows), key=lambda piece: (piece.paper, _position(piece)))


def record_split(db, parent: BenchPiece, bounds: tuple[RectMM, RectMM]) -> tuple[BenchPiece, BenchPiece]:
    if not db.in_transaction:
        raise RuntimeError('分片必须在落刀事务内执行')
    changed = db.execute("UPDATE pieces SET state = 'split' WHERE id = ? AND state = 'on_bench'",
                         (parent.id,)).rowcount
    if changed != 1:
        raise ValueError('纸片已退出刀台')
    first, second = bounds
    return (_create_piece(db, parent.paper, parent.proof_id, parent.id, first),
            _create_piece(db, parent.paper, parent.proof_id, parent.id, second))


def mark_picked(db, piece_id: int) -> None:
    if not db.in_transaction:
        raise RuntimeError('取片必须在交付事务内执行')
    changed = db.execute("UPDATE pieces SET state = 'picked' WHERE id = ? AND state = 'on_bench'",
                         (piece_id,)).rowcount
    if changed != 1:
        raise ValueError('纸片已退出刀台')
