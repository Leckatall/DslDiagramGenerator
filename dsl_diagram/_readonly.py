"""Read-only mapping fields for frozen records."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import TypeVar

K = TypeVar("K")
V = TypeVar("V")


def frozen_mapping(mapping: Mapping[K, V]) -> Mapping[K, V]:
    """Return a read-only copy of ``mapping``."""
    return MappingProxyType(dict(mapping))


def freeze_mapping_fields(record: object, *names: str) -> None:
    """Replace each named mapping field of a frozen ``record`` with a
    read-only copy."""
    for name in names:
        object.__setattr__(record, name, frozen_mapping(getattr(record, name)))
