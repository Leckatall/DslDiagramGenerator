"""Fixture ``broken_*`` entries: each must fail PROVIDER at load with the
entry name, never reach layout."""

from __future__ import annotations

from dsl_diagram.providers import ProviderDescriptor

from . import legacy


class _BadCapabilities(legacy.ElbowTransit):
    capabilities = "content"  # a string, not a set of names


def bad_capabilities() -> ProviderDescriptor:
    return ProviderDescriptor(api=1, providers={"transit": _BadCapabilities()})


def api_two() -> ProviderDescriptor:
    return ProviderDescriptor(api=2, providers={"transit": legacy.ElbowTransit()})


def raising() -> ProviderDescriptor:
    raise RuntimeError("factory failed while building the gateway")
