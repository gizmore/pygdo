from packaging.version import InvalidVersion

from gdo.core.GDT_Version import GDT_Version


class GDT_CodeVersionState(GDT_Version):
    """A version field with a release state derived from its major version."""

    def get_state(self) -> str | None:
        version = self.get_value()
        if version is None:
            return None
        return ('alpha', 'beta', 'prod')[min(version.major, 2)]

    def toVersion(self) -> GDT_Version:
        """Copy the stored version into a plain version field."""
        return GDT_Version(self.get_name()).val(self.get_val())

    def validate(self, val: str | None) -> bool:
        if not super().validate(val):
            return False
        if val:
            try:
                self.to_value(val)
            except InvalidVersion:
                return self.error('err_invalid_code_version')
        return True
