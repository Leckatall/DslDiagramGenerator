"""Font delivery (G05, C6 delivery half): which measured faces a figure
needs, the private CSS alias of each font key, the ``@font-face`` block and
the content-addressed copies a documentation build serves.

Everything here is pure except ``plan`` in ``embed`` mode (it reads the faces
it inlines) and ``copy_faces``. Both re-read the bytes and require the
SHA-256 recorded when the face was measured, so a browser can only ever be
given the face layout measured. Faces are never subset, converted or renamed
(OFL Reserved Font Names); a licence file travels beside each copy (D17).
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from urllib.parse import quote

from ._diagnostics import Code, Diagnostic, DiagramError, Span, Stage
from ._project import ProjectConfig
from ._style import DEFAULT_FONT, EdgeStyle, FontDelivery, ShapeStyle
from ._text_metrics import Fonts

STATIC_FONTS = "dsl-diagram/fonts"
FONT_SYNTHESIS = "font-synthesis:none"
WEIGHTS = (400, 700)
_RESTRICTED = 0x0002  # OS/2 fsType bit 1: restricted licence embedding
_FORMATS = {".ttf": ("font/ttf", "truetype"), ".otf": ("font/otf", "opentype"),
            ".woff": ("font/woff", "woff"), ".woff2": ("font/woff2", "woff2")}
# Characters a src URL may carry into the CSS string unescaped: percent-encoded
# paths and base64 data URIs. Nothing here can close the string, the rule or
# the enclosing <style> element.
_SAFE_SOURCE = re.compile(r"[A-Za-z0-9._~%/:;,+=-]*")


@dataclass(frozen=True)
class Face:
    """One measured face to deliver. ``alias`` is shared by both weights of
    a font key. ``span`` locates the face's TOML value and ``license_span``
    its licence value, for FONT diagnostics."""

    key: str
    weight: int
    family: str
    alias: str
    path: Path
    sha256: str
    fs_type: int = 0
    license: Path | None = None
    span: Span | None = None
    license_span: Span | None = None

    @property
    def static_path(self) -> str:
        """``<sha12>/<file name>`` below ``STATIC_FONTS``, not URL-encoded."""
        return f"{self.sha256[:12]}/{self.path.name}"


@dataclass(frozen=True)
class DeliveryPlan:
    """How one figure gets its faces. ``sources`` holds one CSS ``src`` URL
    per face, or nothing when the URL is only known later (Sphinx visit) or
    the mode is ``name``. ``notes`` explain a downgrade to ``name``."""

    mode: FontDelivery
    faces: tuple[Face, ...] = ()
    sources: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def aliases(self) -> Mapping[str, str]:
        """Font key to alias, for the scoped text rules."""
        return MappingProxyType({face.key: face.alias for face in self.faces})


def face_alias(regular_sha256: str, bold_sha256: str) -> str:
    """The private family name of a registered regular/bold pair. It depends
    only on the faces, so identical faces give identical CSS in every figure
    and two projects that both say "Lato" with different files stay apart."""
    digest = hashlib.sha256(f"{regular_sha256}\n{bold_sha256}".encode("ascii")).hexdigest()
    return f"dsl-{digest[:12]}"


def used_font_keys(looks: Iterable[ShapeStyle | EdgeStyle]) -> frozenset[str]:
    """The font keys the resolved text roles reference. A scene without
    looks (older provider output) uses the default family only."""
    keys: set[str] = set()
    for look in looks:
        if isinstance(look, EdgeStyle):
            keys.add(look.label.font)
            if look.result is not None:
                keys.add(look.result.font)
        else:
            keys.update(style.font for _role, style in look.texts)
    return frozenset(keys or {DEFAULT_FONT})


def select_faces(config: ProjectConfig, fonts: Fonts, keys: Iterable[str]) -> tuple[Face, ...]:
    """The measured faces of ``keys``, in ``config.fonts`` order, 400 then
    700. Raises KeyError for a key the project does not register."""
    wanted = set(keys)
    unknown = wanted - set(config.fonts)
    if unknown:
        raise KeyError(sorted(unknown)[0])
    faces: list[Face] = []
    for key, family in config.fonts.items():
        if key not in wanted:
            continue
        measured = [fonts.face(key, weight) for weight in WEIGHTS]
        alias = face_alias(measured[0].sha256, measured[1].sha256)
        prefix = "" if key == DEFAULT_FONT else f"fonts.{key}."
        licence_key = "font_license" if key == DEFAULT_FONT else f"fonts.{key}.license"
        for weight, face, name in zip(WEIGHTS, measured, ("regular", "bold")):
            faces.append(Face(key, weight, family.family, alias, face.path, face.sha256,
                              face.fs_type, family.license, _span(config, prefix + name),
                              _span(config, licence_key)))
    return tuple(faces)


def check_faces(faces: Sequence[Face], mode: FontDelivery) -> None:
    """Refuse to link or embed a face whose OS/2 ``fsType`` restricts
    embedding, or whose licence cannot be read. Raises DiagramError (FONT)."""
    if FontDelivery(mode) is FontDelivery.NAME:
        return
    errors: list[Diagnostic] = []
    seen: set[Path] = set()
    for face in faces:
        if face.fs_type & _RESTRICTED:
            errors.append(_font_error(
                face.span, f"{face.path.name} ({face.family!r} {face.weight}) has a "
                f"restricted-licence fsType ({face.fs_type}); font_delivery "
                f"{mode.value!r} would distribute it.",
                f"Use a face licensed for web embedding, or set font_delivery = \"name\"."))
        if face.license is not None and face.license not in seen:
            seen.add(face.license)
            try:
                face.license.read_bytes()
            except OSError as exc:
                errors.append(_font_error(
                    face.license_span, f"licence {face.license} cannot be read: "
                    f"{exc.strerror or exc}.", "Provide the licence file or correct the path."))
    if errors:
        raise DiagramError(errors)


def plan(faces: Sequence[Face], mode: FontDelivery, *, base: Path | None = None) -> DeliveryPlan:
    """The delivery of ``faces``. ``link`` with ``base`` (the directory the
    SVG is written to) computes relative URLs now; without ``base`` they come
    from ``face_css(page_uri=...)``. A face with no relative path (another
    drive) downgrades the whole figure to ``name`` with a note. ``embed``
    reads and verifies each face (DiagramError FONT on a changed face)."""
    mode = FontDelivery(mode)
    faces = tuple(faces)
    if mode is FontDelivery.NAME or not faces:
        return DeliveryPlan(FontDelivery.NAME)
    if mode is FontDelivery.EMBED:
        errors: list[Diagnostic] = []
        sources = []
        for face in faces:
            data = _verified_bytes(face, errors)
            mime = _FORMATS.get(face.path.suffix.lower(), _FORMATS[".ttf"])[0]
            sources.append(f"data:{mime};base64,{base64.b64encode(data or b'').decode('ascii')}")
        if errors:
            raise DiagramError(errors)
        return DeliveryPlan(mode, faces, tuple(sources))
    if base is None:
        return DeliveryPlan(mode, faces)
    urls = [relative_url(face.path, base) for face in faces]
    if None in urls:
        missing = faces[urls.index(None)]
        return DeliveryPlan(FontDelivery.NAME, notes=(
            f"font delivery: no relative path from {base} to {missing.path}; "
            "the figure names its fonts only (install them, or use embed).",))
    return DeliveryPlan(mode, faces, tuple(urls))


def face_css(delivery: DeliveryPlan, *, page_uri: str | None = None) -> str:
    """The ``@font-face`` block, one rule per alias and weight, deterministic
    and safe to insert unescaped in SVG or HTML. ``page_uri`` (Sphinx target
    URI of the page) resolves ``link`` plans that have no sources yet."""
    if delivery.mode is FontDelivery.NAME or not delivery.faces:
        return ""
    sources = delivery.sources
    if not sources:
        if page_uri is None:
            raise ValueError("a link plan without sources needs page_uri")
        sources = tuple(page_relative(page_uri, static_uri(face)) for face in delivery.faces)
    rules: list[str] = []
    done: set[tuple[str, int]] = set()
    for face, source in zip(delivery.faces, sources, strict=True):
        if (face.alias, face.weight) in done:
            continue
        done.add((face.alias, face.weight))
        if not _SAFE_SOURCE.fullmatch(source) or not re.fullmatch(r"dsl-[0-9a-f]{12}", face.alias):
            raise ValueError(f"unsafe font source or alias for {face.path.name}")
        hint = _FORMATS.get(face.path.suffix.lower(), _FORMATS[".ttf"])[1]
        rules.append(f'@font-face{{font-family:"{face.alias}";src:url("{source}") '
                     f'format("{hint}");font-weight:{face.weight};font-style:normal;'
                     "font-display:swap}")
    return "\n".join(rules)


def relative_url(target: Path, base: Path) -> str | None:
    """A URL from directory ``base`` to file ``target``, each segment
    percent-encoded (UTF-8). None when no relative path exists."""
    try:
        relative = os.path.relpath(os.path.abspath(target), os.path.abspath(base))
    except ValueError:  # different Windows drives
        return None
    parts = re.split(r"[\\/]", relative) if os.sep == "\\" else relative.split("/")
    return "/".join(quote(part, safe="") for part in parts)


def static_uri(face: Face) -> str:
    """The face's copy, relative to the HTML output root."""
    return f"_static/{STATIC_FONTS}/{face.sha256[:12]}/{quote(face.path.name, safe='')}"


def page_relative(page_uri: str, target: str) -> str:
    """``target`` (relative to the output root) as seen from the page whose
    target URI is ``page_uri``; Sphinx's ``relative_uri`` semantics, so
    ``html`` (``a/b.html``) and ``dirhtml`` (``a/b/``) both work."""
    if target.startswith("/"):
        return target
    base = page_uri.split("#")[0].split("/")
    to = target.split("#")[0].split("/")
    while len(base) > 1 and len(to) > 1 and base[0] == to[0]:
        base.pop(0)
        to.pop(0)
    if base == to:
        return ""
    if len(base) == 1 and to == [""]:
        return "./"
    return "../" * (len(base) - 1) + "/".join(to)


def copy_faces(faces: Iterable[Face], static_dir: Path) -> dict[Face, Path]:
    """Copy each face, and its licence beside it, to
    ``static_dir/STATIC_FONTS/<sha12>/``. The bytes are re-read and must match
    the measured SHA-256. Identical existing files are kept; writes are
    atomic. Raises DiagramError (FONT) with every problem found."""
    root = Path(static_dir) / STATIC_FONTS
    errors: list[Diagnostic] = []
    copied: dict[Face, Path] = {}
    ordered = sorted(set(faces), key=lambda f: (f.sha256, f.path.name, str(f.license or "")))
    for face in ordered:
        data = _verified_bytes(face, errors)
        if data is None:
            continue
        destination = root / face.static_path
        _write(destination, data)
        copied[face] = destination
        if face.license is not None:
            try:
                text = face.license.read_bytes()
            except OSError as exc:
                errors.append(_font_error(face.license_span, f"licence {face.license} cannot "
                                          f"be read: {exc.strerror or exc}.",
                                          "Provide the licence file or correct the path."))
                continue
            beside = destination.parent / face.license.name
            if beside.is_file() and beside.read_bytes() != text:
                digest = hashlib.sha256(text).hexdigest()[:8]
                beside = beside.with_name(f"{face.license.stem}-{digest}{face.license.suffix}")
            _write(beside, text)
    if errors:
        raise DiagramError(errors)
    return copied


def _verified_bytes(face: Face, errors: list[Diagnostic]) -> bytes | None:
    try:
        data = face.path.read_bytes()
    except OSError as exc:
        errors.append(_font_error(face.span, f"face {face.path} cannot be read for delivery: "
                                  f"{exc.strerror or exc}.", "Restore the face and rebuild."))
        return None
    digest = hashlib.sha256(data).hexdigest()
    if digest != face.sha256:
        errors.append(_font_error(
            face.span, f"face {face.path} changed after it was measured "
            f"(SHA-256 {digest[:12]}, measured {face.sha256[:12]}).",
            "Rebuild so layout measures the face that is delivered."))
        return None
    return data


def _write(destination: Path, data: bytes) -> None:
    if destination.is_file() and destination.read_bytes() == data:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=destination.parent, prefix=".dsl-")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(temporary, destination)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _span(config: ProjectConfig, name: str) -> Span | None:
    return config.value_spans.get(name) or config.key_spans.get(name)


def _font_error(span: Span | None, message: str, fix: str) -> Diagnostic:
    return Diagnostic(Code.FONT, message, Stage.CONFIG, span=span, fix=fix,
                      option=None if span else "fonts")
