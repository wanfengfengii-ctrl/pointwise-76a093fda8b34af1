from dataclasses import dataclass

from bench.geometry import compute_blade_run, split_bounds
from bench.pickup import read_pickup
from bench.pieces import read_piece
from bench.receipts import CutReceipt, find_parent_receipt
from proof.artwork import RectMM
from proof.revisions import read_frozen_proof


@dataclass(frozen=True)
class CutLineage:
    paper: str
    proof_id: int
    root_id: int
    piece_id: int
    pickup_id: int
    cuts: tuple[CutReceipt, ...]


class LineageError(ValueError):
    pass


def _read_lineage(db, pickup_id: int) -> CutLineage:
    pickup = read_pickup(db, pickup_id)
    leaf = read_piece(db, pickup.piece_id)
    if leaf.state != 'picked' or leaf.parent_id is None:
        raise LineageError('交班只接受实际取用的裁切子片')
    proof = read_frozen_proof(db, leaf.proof_id)
    if proof.paper != leaf.paper:
        raise LineageError('固定样张与原幅不符')
    seen = {leaf.id}
    piece = leaf
    cuts = []
    while piece.parent_id is not None:
        parent = read_piece(db, piece.parent_id)
        receipt = find_parent_receipt(db, parent.id)
        if (parent.id in seen or parent.state != 'split' or parent.proof_id != proof.id
                or parent.paper != proof.paper or receipt is None or receipt.paper != proof.paper
                or piece.id not in receipt.children):
            raise LineageError('纸片的父片与实际首执无法对应')
        if not cuts and receipt.id != pickup.cut_id:
            raise LineageError('取片首执与生片首执不符')
        if cuts and receipt.id >= cuts[-1].id:
            raise LineageError('父片首执须早于子片首执')
        if receipt.run != compute_blade_run(parent.bounds, receipt.line):
            raise LineageError('首执刀程与实际父片边界不符')
        children = tuple(read_piece(db, child_id) for child_id in receipt.children)
        if (any(child.parent_id != parent.id or child.proof_id != proof.id or child.paper != proof.paper
                for child in children)
                or tuple(child.bounds for child in children) != split_bounds(parent.bounds, receipt.line)):
            raise LineageError('首执子片与实际裁切边界不符')
        cuts.append(receipt)
        seen.add(parent.id)
        piece = parent
    if piece.bounds != RectMM(0, 0, proof.stock.width, proof.stock.height):
        raise LineageError('根片与固定样张的原幅边界不符')
    return CutLineage(proof.paper, proof.id, piece.id, leaf.id, pickup.id, tuple(reversed(cuts)))


def read_cut_lineage(db, pickup_id: int) -> CutLineage:
    try:
        return _read_lineage(db, pickup_id)
    except LineageError:
        raise
    except (KeyError, ValueError) as error:
        raise LineageError('无法核实实际取片与裁切出处') from error
