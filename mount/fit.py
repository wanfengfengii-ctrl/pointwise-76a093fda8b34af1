from dataclasses import dataclass

from mount.orientation import Orientation, as_orientation, orient_grain, oriented_sheet_bounds, rotate_bounds
from mount.windows import MountWindow, mounting_bounds
from proof.artwork import RectMM
from proof.paper import GrainAxis
from proof.revisions import FrozenProof


@dataclass(frozen=True)
class FitResult:
    artwork: RectMM
    sheet: RectMM
    outer: RectMM
    artwork_visible: bool
    outside_edges: tuple[str, ...]
    paper_grain: GrainAxis
    grain_matches: bool

    @property
    def ok(self) -> bool:
        return self.artwork_visible and not self.outside_edges and self.grain_matches


def evaluate_fit(proof: FrozenProof, piece: RectMM, window: MountWindow,
                 orientation: Orientation) -> FitResult:
    orientation = as_orientation(orientation)
    sheet = oriented_sheet_bounds(piece.width, piece.height, orientation)
    artwork = rotate_bounds(proof.artwork.relative_to(piece), piece.width, piece.height, orientation)
    visible = piece.contains(proof.artwork) and window.opening.contains(artwork)
    outer = mounting_bounds(window)
    overshoot = (('左', outer.left < sheet.left), ('上', outer.top < sheet.top),
                 ('右', outer.right > sheet.right), ('下', outer.bottom > sheet.bottom))
    grain = orient_grain(proof.stock.grain, orientation)
    return FitResult(artwork, sheet, outer, visible,
                     tuple(edge for edge, outside in overshoot if outside), grain, grain == window.grain)
