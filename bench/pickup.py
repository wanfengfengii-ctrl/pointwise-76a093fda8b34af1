from dataclasses import dataclass

from bench.pieces import mark_picked, read_piece
from bench.receipts import read_receipt
from proof.intake import transaction


@dataclass(frozen=True)
class Pickup:
    id: int
    cut_id: int
    piece_id: int


class PickupRejected(ValueError):
    pass


def init_pickups(db):
    db.execute('''CREATE TABLE IF NOT EXISTS pickups (
        id INTEGER PRIMARY KEY, cut_id INTEGER NOT NULL REFERENCES cut_receipts(id),
        piece_id INTEGER NOT NULL UNIQUE REFERENCES pieces(id)
    )''')


def take_piece(db, cut_id: int, piece_id: int) -> Pickup:
    with transaction(db):
        try:
            receipt = read_receipt(db, cut_id)
            piece = read_piece(db, piece_id)
        except KeyError as error:
            raise PickupRejected('实裁首执或纸片未知') from error
        if (piece_id not in receipt.children or piece.parent_id != receipt.parent_id
                or piece.paper != receipt.paper):
            raise PickupRejected('该纸片并非此首执裁出的子片')
        if piece.state != 'on_bench':
            raise PickupRejected('纸片已退出刀台')
        mark_picked(db, piece_id)
        cursor = db.execute('INSERT INTO pickups (cut_id, piece_id) VALUES (?, ?)', (cut_id, piece_id))
        return Pickup(cursor.lastrowid, cut_id, piece_id)


def read_pickup(db, pickup_id: int) -> Pickup:
    row = db.execute('SELECT * FROM pickups WHERE id = ?', (pickup_id,)).fetchone()
    if row is None:
        raise KeyError('未知取片号')
    return Pickup(row['id'], row['cut_id'], row['piece_id'])


def find_piece_pickup(db, piece_id: int) -> Pickup | None:
    row = db.execute('SELECT * FROM pickups WHERE piece_id = ?', (piece_id,)).fetchone()
    return Pickup(row['id'], row['cut_id'], row['piece_id']) if row is not None else None
