from dataclasses import dataclass

from bench.geometry import BladeRun, CutLine, InvalidCutLine, compute_blade_run
from bench.pieces import list_on_bench_descendants, read_piece


@dataclass(frozen=True)
class CutSelection:
    paper: str
    piece_id: int
    line: CutLine
    run: BladeRun


class SelectionError(ValueError):
    pass


def resolve_selection(db, paper: str, piece_id: int, line: CutLine) -> CutSelection:
    try:
        piece = read_piece(db, piece_id)
    except KeyError as error:
        raise SelectionError('未知所选纸片') from error
    if piece.paper != paper or piece.state != 'on_bench':
        raise SelectionError('所选纸片不在该原幅刀台上')
    try:
        return CutSelection(paper, piece.id, line, compute_blade_run(piece.bounds, line))
    except InvalidCutLine as error:
        raise SelectionError(str(error)) from error


def list_cut_candidates(db, original: CutSelection) -> tuple[CutSelection, ...]:
    candidates = []
    for piece in list_on_bench_descendants(db, original.piece_id):
        try:
            run = compute_blade_run(piece.bounds, original.line)
        except InvalidCutLine:
            continue
        candidates.append(CutSelection(piece.paper, piece.id, original.line, run))
    return tuple(candidates)
