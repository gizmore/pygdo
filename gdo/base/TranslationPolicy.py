from enum import StrEnum


class TranslationErrorMode(StrEnum):
    KEEP = 'keep'
    RAISE = 'raise'
    PRINT = 'print'
    CLEAR = 'clear'

    def fallback(self, original: str, error: Exception) -> str:
        if self is self.RAISE:
            raise error
        if self is self.KEEP:
            return original
        if self is self.PRINT:
            return str(error)
        return ''
