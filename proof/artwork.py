from dataclasses import dataclass


@dataclass(frozen=True)
class RectMM:
    left: int
    top: int
    right: int
    bottom: int

    def __post_init__(self):
        if any(type(edge) is not int for edge in self.as_list()):
            raise ValueError('矩形边界须为整数毫米')
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError('矩形宽高须为正')

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def as_list(self) -> list[int]:
        return [self.left, self.top, self.right, self.bottom]

    def contains(self, other: 'RectMM') -> bool:
        return (self.left <= other.left and self.top <= other.top
                and other.right <= self.right and other.bottom <= self.bottom)

    def relative_to(self, sheet: 'RectMM') -> 'RectMM':
        return RectMM(self.left - sheet.left, self.top - sheet.top,
                      self.right - sheet.left, self.bottom - sheet.top)


def validate_artwork(artwork: RectMM, stock_bounds: RectMM) -> None:
    if not stock_bounds.contains(artwork):
        raise ValueError('图框须完整位于原幅内')
