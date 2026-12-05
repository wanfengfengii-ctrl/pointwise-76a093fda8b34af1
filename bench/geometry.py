from dataclasses import dataclass

from proof.artwork import RectMM


class InvalidCutLine(ValueError):
    pass


@dataclass(frozen=True)
class CutLine:
    axis: str
    mm: int

    def __post_init__(self):
        if self.axis not in ('x', 'y') or type(self.mm) is not int:
            raise InvalidCutLine('刀线须为 x 或 y 轴上的整数毫米位置')


@dataclass(frozen=True)
class BladeRun:
    start: tuple[int, int]
    end: tuple[int, int]

    def __post_init__(self):
        for point in (self.start, self.end):
            if len(point) != 2 or any(type(coordinate) is not int for coordinate in point):
                raise InvalidCutLine('刀程端点须为整数毫米坐标')


def compute_blade_run(bounds: RectMM, line: CutLine) -> BladeRun:
    if line.axis == 'x' and bounds.left < line.mm < bounds.right:
        return BladeRun((line.mm, bounds.top), (line.mm, bounds.bottom))
    if line.axis == 'y' and bounds.top < line.mm < bounds.bottom:
        return BladeRun((bounds.left, line.mm), (bounds.right, line.mm))
    raise InvalidCutLine('刀线须严格位于所选片内')


def split_bounds(bounds: RectMM, line: CutLine) -> tuple[RectMM, RectMM]:
    compute_blade_run(bounds, line)
    if line.axis == 'x':
        return (RectMM(bounds.left, bounds.top, line.mm, bounds.bottom),
                RectMM(line.mm, bounds.top, bounds.right, bounds.bottom))
    return (RectMM(bounds.left, bounds.top, bounds.right, line.mm),
            RectMM(bounds.left, line.mm, bounds.right, bounds.bottom))
