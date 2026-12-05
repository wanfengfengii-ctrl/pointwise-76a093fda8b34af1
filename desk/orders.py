import json
from dataclasses import dataclass

from bench.cuts import OrderSelectionConflict, execute_confirmed_cut
from bench.geometry import BladeRun, CutLine
from bench.receipts import CutReceipt
from desk.selection import CutSelection, resolve_selection
from proof.intake import transaction


@dataclass(frozen=True)
class CutOrder:
    id: int
    selection: CutSelection


def init_orders(db):
    db.execute('''CREATE TABLE IF NOT EXISTS cut_orders (
        id INTEGER PRIMARY KEY, paper TEXT NOT NULL REFERENCES proof_drafts(paper),
        piece_id INTEGER NOT NULL REFERENCES pieces(id), axis TEXT NOT NULL,
        position TEXT NOT NULL, run TEXT NOT NULL
    )''')


def issue_order(db, paper: str, piece_id: int, line: CutLine) -> CutOrder:
    with transaction(db):
        selection = resolve_selection(db, paper, piece_id, line)
        run = selection.run
        cursor = db.execute('''INSERT INTO cut_orders (paper, piece_id, axis, position, run)
            VALUES (?, ?, ?, ?, ?)''', (paper, piece_id, line.axis, str(line.mm),
                                        json.dumps([run.start, run.end])))
        return CutOrder(cursor.lastrowid, selection)


def read_order(db, order_id: int) -> CutOrder:
    row = db.execute('SELECT * FROM cut_orders WHERE id = ?', (order_id,)).fetchone()
    if row is None:
        raise KeyError('未知裁单号')
    start, end = json.loads(row['run'])
    selection = CutSelection(row['paper'], row['piece_id'], CutLine(row['axis'], int(row['position'])),
                             BladeRun(tuple(start), tuple(end)))
    return CutOrder(order_id, selection)


def submit_order(db, order_id: int, submitted: CutSelection) -> CutReceipt:
    original = read_order(db, order_id).selection
    if submitted != original:
        raise OrderSelectionConflict()
    return execute_confirmed_cut(db, order_id, original.paper, original.piece_id,
                                 original.line, original.run)
