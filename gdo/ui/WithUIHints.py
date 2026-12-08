from typing import Self


class WithUIHints:
    def shrink(self, enabled: bool = True) -> Self:
        self._shrink = enabled
        return self

    def is_shrink(self) -> bool:
        return getattr(self, '_shrink', False)
