from bench.geometry import BladeRun, CutLine, InvalidCutLine, compute_blade_run, split_bounds
from bench.pieces import BenchPiece, read_piece, record_split
from bench.receipts import CutReceipt, find_order_receipt, store_receipt
from proof.intake import transaction


class CutScopeChanged(ValueError):
    def __init__(self):
        super().__init__('原确认范围已变')


class OrderSelectionConflict(ValueError):
    def __init__(self):
        super().__init__('同一裁单号不能改选纸片或刀程')


def _land(db, piece: BenchPiece, line: CutLine, run: BladeRun,
          order_id: int | None) -> CutReceipt:
    first, second = record_split(db, piece, split_bounds(piece.bounds, line))
    return store_receipt(db, piece.paper, piece.id, line, run, (first.id, second.id), order_id)


def execute_confirmed_cut(db, order_id: int, paper: str, piece_id: int,
                          line: CutLine, confirmed_run: BladeRun) -> CutReceipt:
    """Accept an order and its authenticated selection from the order desk."""
    with transaction(db):
        receipt = find_order_receipt(db, order_id)
        if receipt is not None:
            if (receipt.paper, receipt.parent_id, receipt.line, receipt.run) != (
                    paper, piece_id, line, confirmed_run):
                raise OrderSelectionConflict()
            return receipt
        piece = read_piece(db, piece_id)
        if piece.paper != paper or piece.state != 'on_bench':
            raise CutScopeChanged()
        try:
            actual_run = compute_blade_run(piece.bounds, line)
        except InvalidCutLine as error:
            raise CutScopeChanged() from error
        if actual_run != confirmed_run:
            raise CutScopeChanged()
        return _land(db, piece, line, actual_run, order_id)


def cut_at_bench(db, paper: str, piece_id: int, line: CutLine) -> CutReceipt:
    with transaction(db):
        piece = read_piece(db, piece_id)
        if piece.paper != paper or piece.state != 'on_bench':
            raise ValueError('所选纸片不属于该原幅的在台片')
        run = compute_blade_run(piece.bounds, line)
        return _land(db, piece, line, run, None)
