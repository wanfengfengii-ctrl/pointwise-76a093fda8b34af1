import json
from dataclasses import asdict, dataclass

from proof.artwork import RectMM, validate_artwork
from proof.intake import read_proof_draft, transaction, unpack_stock
from proof.margins import MarginsMM, expand_bounds
from proof.paper import PaperStock


@dataclass(frozen=True)
class FrozenProof:
    id: int
    paper: str
    stock: PaperStock
    artwork: RectMM
    margins: MarginsMM
    outer: RectMM


def init_revisions(db):
    db.execute('''CREATE TABLE IF NOT EXISTS frozen_proofs (
        id INTEGER PRIMARY KEY, paper TEXT NOT NULL REFERENCES proof_drafts(paper),
        snapshot TEXT NOT NULL
    )''')


def freeze_proof(db, paper: str) -> FrozenProof:
    with transaction(db):
        draft = read_proof_draft(db, paper)
        stock_bounds = RectMM(0, 0, draft.stock.width, draft.stock.height)
        validate_artwork(draft.artwork, stock_bounds)
        outer = expand_bounds(draft.artwork, draft.margins)
        if not stock_bounds.contains(outer):
            raise ValueError('图框连同四边留量超出原幅')
        snapshot = asdict(draft)
        del snapshot['paper']
        snapshot['outer'] = asdict(outer)
        cursor = db.execute('INSERT INTO frozen_proofs (paper, snapshot) VALUES (?, ?)',
                            (paper, json.dumps(snapshot)))
        return FrozenProof(cursor.lastrowid, paper, draft.stock, draft.artwork, draft.margins, outer)


def read_frozen_proof(db, proof_id: int) -> FrozenProof:
    row = db.execute('SELECT * FROM frozen_proofs WHERE id = ?', (proof_id,)).fetchone()
    if row is None:
        raise KeyError('未知固定样张号')
    data = json.loads(row['snapshot'])
    return FrozenProof(proof_id, row['paper'], unpack_stock(data['stock']),
                       RectMM(**data['artwork']), MarginsMM(**data['margins']),
                       RectMM(**data['outer']))
