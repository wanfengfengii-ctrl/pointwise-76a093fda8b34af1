from enum import IntEnum

from proof.artwork import RectMM
from proof.paper import GrainAxis


class Orientation(IntEnum):
    ORIGINAL = 0
    CLOCKWISE = 90
    HALF_TURN = 180
    COUNTERCLOCKWISE = 270


def as_orientation(value: int) -> Orientation:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError('朝向须为 0、90、180 或 270 度')
    try:
        return Orientation(value)
    except ValueError as error:
        raise ValueError('朝向须为 0、90、180 或 270 度') from error


def oriented_sheet_bounds(width: int, height: int, orientation: Orientation) -> RectMM:
    if orientation in (Orientation.CLOCKWISE, Orientation.COUNTERCLOCKWISE):
        return RectMM(0, 0, height, width)
    return RectMM(0, 0, width, height)


def rotate_bounds(bounds: RectMM, width: int, height: int, orientation: Orientation) -> RectMM:
    left, top, right, bottom = bounds.as_list()
    if orientation == Orientation.CLOCKWISE:
        return RectMM(height - bottom, left, height - top, right)
    if orientation == Orientation.HALF_TURN:
        return RectMM(width - right, height - bottom, width - left, height - top)
    if orientation == Orientation.COUNTERCLOCKWISE:
        return RectMM(top, width - right, bottom, width - left)
    return bounds


def orient_grain(grain: GrainAxis, orientation: Orientation) -> GrainAxis:
    if orientation in (Orientation.CLOCKWISE, Orientation.COUNTERCLOCKWISE):
        return GrainAxis.Y if grain == GrainAxis.X else GrainAxis.X
    return grain
