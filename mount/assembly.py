import json
from dataclasses import asdict, dataclass

from bench.pickup import Pickup, read_pickup
from bench.pieces import read_piece
from mount.fit import FitResult, evaluate_fit
from mount.orientation import Orientation, as_orientation
from mount.windows import MountWindow
from proof.artwork import RectMM
from proof.intake import transaction
from proof.margins import MarginsMM
from proof.paper import GrainAxis
from proof.revisions import read_frozen_proof


@dataclass(frozen=True)
class Trial:
    id: int
    pickup_id: int
    window: MountWindow
    orientation: Orientation
    fit: FitResult


def init_trials(db):
    db.execute('''CREATE TABLE IF NOT EXISTS trials (
        id INTEGER PRIMARY KEY, pickup_id INTEGER NOT NULL REFERENCES pickups(id),
        orientation INTEGER NOT NULL, window TEXT NOT NULL, fit TEXT NOT NULL
    )''')


def fit_pickup(db, pickup: Pickup, window: MountWindow, orientation: Orientation) -> FitResult:
    piece = read_piece(db, pickup.piece_id)
    if piece.state != 'picked':
        raise ValueError('纸片尚无有效的实取状态')
    proof = read_frozen_proof(db, piece.proof_id)
    return evaluate_fit(proof, piece.bounds, window, orientation)


def save_trial(db, pickup_id: int, window: MountWindow, orientation: Orientation) -> Trial:
    orientation = as_orientation(orientation)
    if not isinstance(window, MountWindow):
        raise ValueError('缺少窗口参数')
    with transaction(db):
        pickup = read_pickup(db, pickup_id)
        fit = fit_pickup(db, pickup, window, orientation)
        cursor = db.execute('''INSERT INTO trials (pickup_id, orientation, window, fit)
            VALUES (?, ?, ?, ?)''', (pickup.id, int(orientation), json.dumps(asdict(window)),
                                      json.dumps(asdict(fit))))
        return Trial(cursor.lastrowid, pickup.id, window, orientation, fit)


def read_trial(db, trial_id: int) -> Trial:
    row = db.execute('SELECT * FROM trials WHERE id = ?', (trial_id,)).fetchone()
    if row is None:
        raise KeyError('未知试装号')
    window = json.loads(row['window'])
    fit = json.loads(row['fit'])
    return Trial(trial_id, row['pickup_id'],
                 MountWindow(RectMM(**window['opening']), MarginsMM(**window['margins']),
                             GrainAxis(window['grain'])),
                 Orientation(row['orientation']),
                 FitResult(RectMM(**fit['artwork']), RectMM(**fit['sheet']), RectMM(**fit['outer']),
                           fit['artwork_visible'], tuple(fit['outside_edges']),
                           GrainAxis(fit['paper_grain']), fit['grain_matches']))
