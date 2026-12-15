"""Installed-provider discovery: allowlisted entry points, descriptor checks
and project kind aliases (spec H).

Only names the host allowlists are loaded, from entry-point group
``dsl_diagram.providers``. Loading runs Python with host privileges, so only
trusted code belongs on the list. Nothing in a diagram or TOML file can
supply an import path.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from importlib import metadata
from types import MappingProxyType

from .model import (
    API_VERSION,
    Code,
    Diagnostic,
    DiagramError,
    ProjectConfig,
    Provider,
    ProviderDescriptor,
    Registry,
    Role,
    Side,
    Stage,
)

GROUP = "dsl_diagram.providers"
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
OPERATIONS = ("measure", "slots", "route", "paint")

EntryPoints = Callable[[], Iterable[metadata.EntryPoint]]


def installed_entry_points() -> Iterable[metadata.EntryPoint]:
    return metadata.entry_points(group=GROUP)


def build_registry(
    builtins: Mapping[str, Provider],
    names: Sequence[str],
    config: ProjectConfig,
    *,
    option: str,
    entry_points: EntryPoints | None = None,
) -> Registry:
    """``builtins`` plus each allowlisted entry point as ``entry.local``,
    then every project kind alias checked against the result.

    Raises DiagramError (PROVIDER) for a missing or ambiguous entry, a failed
    load, an incompatible API, an invalid provider, a duplicate registration
    or a project alias naming an unregistered provider. ``entry_points``
    replaces installed discovery (tests)."""
    registry: dict[str, Provider] = dict(builtins)
    errors: list[Diagnostic] = []
    cause: BaseException | None = None

    def fail(name: str, reason: str, fix: str) -> None:
        errors.append(
            Diagnostic(
                Code.PROVIDER,
                f"provider {name!r}: {reason}",
                Stage.PROVIDER,
                fix=fix,
                option=option,
            )
        )

    available = list((entry_points or installed_entry_points)())
    seen: set[str] = set()
    for name in names:
        if name in seen:
            fail(name, "listed more than once", f"List {name!r} once.")
            continue
        seen.add(name)
        if not NAME.match(name):
            fail(name, "is not a valid entry-point name", "Use an identifier.")
            continue
        matches = [ep for ep in available if ep.name == name and ep.group == GROUP]
        # One owner is one (distribution, target): the same distribution
        # discovered twice is one entry; two distributions are ambiguous even
        # when their import strings are identical.
        distinct = {(_dist_name(ep), ep.value) for ep in matches}
        if not matches:
            fail(
                name,
                f"no installed entry point in group {GROUP!r}",
                f"Install the package providing {name!r} or remove it from {option}.",
            )
            continue
        if len(distinct) > 1:
            owners = ", ".join(sorted(_owner(ep) for ep in matches))
            fail(name, f"ambiguous: claimed by {owners}", "Uninstall all but one package.")
            continue
        try:
            loaded = matches[0].load()
            descriptor = loaded() if callable(loaded) else loaded
        except Exception as exc:  # noqa: BLE001 - plugin factories can raise arbitrary exceptions
            cause = cause or exc
            fail(name, f"failed to load: {type(exc).__name__}: {exc}", "Fix or reinstall the package.")
            continue
        problem = descriptor_problem(descriptor)
        if problem:
            fail(name, problem, f"Install a version of {name!r} supporting API {API_VERSION}.")
            continue
        for local, provider in descriptor.providers.items():
            qualified = f"{name}.{local}"
            if qualified in registry:
                fail(name, f"duplicate registration {qualified!r}", "Rename the local provider.")
                continue
            registry[qualified] = provider

    if not errors:
        errors.extend(_unregistered_kinds(registry, config, option))
    if errors:
        raise DiagramError(errors) from cause
    return MappingProxyType(registry)


def _unregistered_kinds(registry: Mapping[str, Provider], config: ProjectConfig,
                        option: str) -> list[Diagnostic]:
    """A PROVIDER diagnostic for each project kind alias naming no provider."""
    found = []
    for alias, target in config.kinds.items():
        if target in registry:
            continue
        entry = target.split(".", 1)[0]
        span = config.value_spans.get(f"kinds.{alias}")
        found.append(
            Diagnostic(
                Code.PROVIDER,
                f"kind {alias!r} maps to {target!r}, which is not registered",
                Stage.PROVIDER,
                span=span,
                fix=f"Enable the installed entry point {entry!r} in {option} or remove the mapping.",
                option=None if span else option,
            )
        )
    return found


def _dist_name(ep: metadata.EntryPoint) -> str | None:
    dist = getattr(ep, "dist", None)
    return None if dist is None else str(dist.name)


def _owner(ep: metadata.EntryPoint) -> str:
    dist = _dist_name(ep)
    return f"{dist} ({ep.value})" if dist is not None else ep.value


def descriptor_problem(descriptor: object) -> str | None:
    """Why a loaded entry point cannot be registered, or None."""
    if not isinstance(descriptor, ProviderDescriptor):
        return f"returned {type(descriptor).__name__}, not a ProviderDescriptor"
    api = descriptor.api
    if type(api) is not int or api != API_VERSION:
        return f"declares API {api!r}; this host supports API {API_VERSION}"
    if not descriptor.providers:
        return "declares no providers"
    for local, provider in descriptor.providers.items():
        if not isinstance(local, str) or not NAME.match(local):
            return f"local name {local!r} is not an identifier"
        role = getattr(provider, "role", None)
        if not isinstance(role, Role):
            return f"{local!r} declares no valid role"
        missing = [op for op in OPERATIONS if not callable(getattr(provider, op, None))]
        if missing:
            return f"{local!r} does not implement {', '.join(missing)}"
        if role is Role.MESSAGE and not isinstance(getattr(provider, "dash", None), tuple):
            return f"message provider {local!r} declares no dash tuple"
        problem = _declaration_problem(local, provider, role)
        if problem is not None:
            return problem
    return None


def _declaration_problem(local: str, provider: object, role: Role) -> str | None:
    """Optional C7 attributes: ``capabilities`` a set or tuple of strings
    (unknown names are allowed), ``passages`` only on transits, as pairs of
    distinct sides."""
    capabilities = getattr(provider, "capabilities", None)
    if capabilities is not None and (
            not isinstance(capabilities, (set, frozenset, tuple))
            or not all(isinstance(name, str) for name in capabilities)):
        return f"{local!r} declares capabilities {capabilities!r}, not a set of names"
    passages = getattr(provider, "passages", None)
    if passages is None:
        return None
    if role is not Role.TRANSIT:
        return f"{local!r} declares passages but is not a transit"
    if not isinstance(passages, (set, frozenset, tuple)) or not all(
            isinstance(pair, tuple) and len(pair) == 2 and all(isinstance(side, Side) for side in pair)
            and pair[0] is not pair[1] for pair in passages):
        return f"{local!r} declares passages {passages!r}, not (entry, exit) pairs of distinct sides"
    return None
