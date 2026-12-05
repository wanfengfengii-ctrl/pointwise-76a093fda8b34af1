from dataclasses import dataclass

from bench.pickup import read_pickup
from mount.assembly import Trial, fit_pickup, read_trial
from proof.intake import transaction


@dataclass(frozen=True)
class MountedPiece:
    id: int
    piece_id: int
    pickup_id: int
    trial: Trial


class MountRejected(ValueError):
    pass


def init_mounts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS mounts (
        id INTEGER PRIMARY KEY, piece_id INTEGER NOT NULL UNIQUE REFERENCES pieces(id),
        pickup_id INTEGER NOT NULL UNIQUE REFERENCES pickups(id),
        trial_id INTEGER NOT NULL REFERENCES trials(id)
    )''')


def fix_mount(db, trial_id: int) -> MountedPiece:
    with transaction(db):
        try:
            trial = read_trial(db, trial_id)
            pickup = read_pickup(db, trial.pickup_id)
        except KeyError as error:
            raise MountRejected('固定成件需要有效试装及实取记录') from error
        if not trial.fit.ok or fit_pickup(db, pickup, trial.window, trial.orientation) != trial.fit:
            raise MountRejected('试装不符合固定条件')
        if find_piece_mount(db, pickup.piece_id) is not None:
            raise MountRejected('该实取片已用于成件')
        cursor = db.execute('INSERT INTO mounts (piece_id, pickup_id, trial_id) VALUES (?, ?, ?)',
                            (pickup.piece_id, pickup.id, trial.id))
        return MountedPiece(cursor.lastrowid, pickup.piece_id, pickup.id, trial)


def _decode(db, row) -> MountedPiece:
    return MountedPiece(row['id'], row['piece_id'], row['pickup_id'], read_trial(db, row['trial_id']))


def read_fixed_mount(db, mount_id: int) -> MountedPiece:
    row = db.execute('SELECT * FROM mounts WHERE id = ?', (mount_id,)).fetchone()
    if row is None:
        raise KeyError('未知固定成件号')
    return _decode(db, row)


def find_piece_mount(db, piece_id: int) -> MountedPiece | None:
    row = db.execute('SELECT * FROM mounts WHERE piece_id = ?', (piece_id,)).fetchone()
    return _decode(db, row) if row is not None else None
