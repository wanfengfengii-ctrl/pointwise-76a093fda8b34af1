import json
from dataclasses import dataclass

from bench.geometry import BladeRun, CutLine


@dataclass(frozen=True)
class CutReceipt:
    id: int
    paper: str
    parent_id: int
    line: CutLine
    run: BladeRun
    children: tuple[int, int]
    order_id: int | None


def init_receipts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS cut_receipts (
        id INTEGER PRIMARY KEY, paper TEXT NOT NULL REFERENCES proof_drafts(paper),
        parent_id INTEGER NOT NULL UNIQUE REFERENCES pieces(id),
        axis TEXT NOT NULL, position TEXT NOT NULL, run TEXT NOT NULL,
        first_child INTEGER NOT NULL REFERENCES pieces(id),
        second_child INTEGER NOT NULL REFERENCES pieces(id), order_id INTEGER UNIQUE,
        CHECK (first_child <> second_child)
    )''')


def store_receipt(db, paper, parent_id, line, run, children, order_id) -> CutReceipt:
    if not db.in_transaction:
        raise RuntimeError('实裁首执必须随分片提交')
    cursor = db.execute('''INSERT INTO cut_receipts
        (paper, parent_id, axis, position, run, first_child, second_child, order_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
        (paper, parent_id, line.axis, str(line.mm), json.dumps([run.start, run.end]),
         children[0], children[1], order_id))
    return CutReceipt(cursor.lastrowid, paper, parent_id, line, run, children, order_id)


def _decode(row) -> CutReceipt:
    start, end = json.loads(row['run'])
    return CutReceipt(row['id'], row['paper'], row['parent_id'],
                      CutLine(row['axis'], int(row['position'])), BladeRun(tuple(start), tuple(end)),
                      (row['first_child'], row['second_child']), row['order_id'])


def read_receipt(db, cut_id: int) -> CutReceipt:
    row = db.execute('SELECT * FROM cut_receipts WHERE id = ?', (cut_id,)).fetchone()
    if row is None:
        raise KeyError('未知实裁首执')
    return _decode(row)


def find_order_receipt(db, order_id: int) -> CutReceipt | None:
    row = db.execute('SELECT * FROM cut_receipts WHERE order_id = ?', (order_id,)).fetchone()
    return _decode(row) if row is not None else None


def find_parent_receipt(db, parent_id: int) -> CutReceipt | None:
    row = db.execute('SELECT * FROM cut_receipts WHERE parent_id = ?', (parent_id,)).fetchone()
    return _decode(row) if row is not None else None
