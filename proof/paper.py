from dataclasses import dataclass
from enum import StrEnum


class GrainAxis(StrEnum):
    X = 'x'
    Y = 'y'


@dataclass(frozen=True)
class PaperStock:
    width: int
    height: int
    grain: GrainAxis

    def __post_init__(self):
        validate_stock(self)


def validate_stock(stock: PaperStock) -> None:
    if any(type(size) is not int or size <= 0 for size in (stock.width, stock.height)):
        raise ValueError('原幅宽高须为正整数毫米')
    if not isinstance(stock.grain, GrainAxis):
        raise ValueError('纸纹轴须为 x 或 y')
