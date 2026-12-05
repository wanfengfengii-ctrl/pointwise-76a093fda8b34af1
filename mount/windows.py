from dataclasses import dataclass

from proof.artwork import RectMM
from proof.margins import MarginsMM, expand_bounds
from proof.paper import GrainAxis


@dataclass(frozen=True)
class MountWindow:
    opening: RectMM
    margins: MarginsMM
    grain: GrainAxis

    def __post_init__(self):
        if not isinstance(self.opening, RectMM) or not isinstance(self.margins, MarginsMM):
            raise ValueError('须提供窗口及四边留量')
        if not isinstance(self.grain, GrainAxis):
            raise ValueError('窗口纸纹轴须为 x 或 y')


def mounting_bounds(window: MountWindow) -> RectMM:
    return expand_bounds(window.opening, window.margins)
