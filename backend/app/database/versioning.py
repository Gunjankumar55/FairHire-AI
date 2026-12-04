"""Semantic versions stored compatibly in existing SQLite integer columns."""
import re

from sqlalchemy import Integer
from sqlalchemy.types import TypeDecorator


_VERSION_SCALE = 1000
_VERSION_PATTERN = re.compile(r"^(\d+)(?:\.(\d+))?$")


def parse_version(value: str | int | float) -> tuple[int, int]:
    if isinstance(value, int):
        if value >= _VERSION_SCALE:
            return divmod(value, _VERSION_SCALE)
        return value, 0

    match = _VERSION_PATTERN.fullmatch(str(value))
    if not match:
        raise ValueError(f"Invalid semantic version: {value!r}")
    return int(match.group(1)), int(match.group(2) or 0)


def format_version(value: str | int | float) -> str:
    major, minor = parse_version(value)
    return f"{major}.{minor}"


def bump_minor(value: str | int | float) -> str:
    major, minor = parse_version(value)
    return f"{major}.{minor + 1}"


def bump_major(value: str | int | float) -> str:
    major, _ = parse_version(value)
    return f"{major + 1}.0"


class SemanticVersionCode(TypeDecorator[str]):
    """Encode ``major.minor`` as an integer while reading legacy integers as ``major.0``."""

    impl = Integer
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, int) and value >= _VERSION_SCALE:
            return value
        major, minor = parse_version(value)
        if minor >= _VERSION_SCALE:
            raise ValueError("Semantic-version minor component is too large.")
        return major * _VERSION_SCALE + minor

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return format_version(value)
