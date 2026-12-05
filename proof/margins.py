from dataclasses import dataclass

from proof.artwork import RectMM


@dataclass(frozen=True)
class MarginsMM:
    left: int
    top: int
    right: int
    bottom: int

    def __post_init__(self):
        edges = (self.left, self.top, self.right, self.bottom)
        if any(type(edge) is not int or edge < 0 for edge in edges):
            raise ValueError('四边留量须为非负整数毫米')


def expand_bounds(bounds: RectMM, margins: MarginsMM) -> RectMM:
    return RectMM(bounds.left - margins.left, bounds.top - margins.top,
                  bounds.right + margins.right, bounds.bottom + margins.bottom)
