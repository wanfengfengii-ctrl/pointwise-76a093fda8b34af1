from dataclasses import dataclass

from bench.pickup import find_piece_pickup
from bench.pieces import BenchPiece, list_current_pieces
from handoff.register import find_mount_handoff
from mount.release import find_piece_mount


@dataclass(frozen=True)
class LeftoverEntry:
    piece: BenchPiece
    status: str
    pickup_id: int | None = None
    mount_id: int | None = None


def list_leftovers(db) -> tuple[LeftoverEntry, ...]:
    entries = []
    for piece in list_current_pieces(db):
        if piece.state == 'on_bench':
            entries.append(LeftoverEntry(piece, 'on_bench'))
            continue
        pickup = find_piece_pickup(db, piece.id)
        if pickup is None:
            raise ValueError('已取片缺少实际取片记录')
        mount = find_piece_mount(db, piece.id)
        if mount is None:
            entries.append(LeftoverEntry(piece, 'picked', pickup.id))
        elif find_mount_handoff(db, mount.id) is None:
            entries.append(LeftoverEntry(piece, 'mounted', pickup.id, mount.id))
    return tuple(entries)
