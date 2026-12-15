"""G05 font delivery module: aliases, face selection, URLs, CSS, checks and copies."""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from dsl_diagram import _font_delivery as fd
from dsl_diagram._style import FontDelivery
from dsl_diagram._text_metrics import Fonts
from dsl_diagram.language import load_config, parse, resolve
from dsl_diagram.metrics import load_face, load_fonts
from dsl_diagram.model import Code, DiagramError
from dsl_diagram.providers import load_registry

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures" / "fonts"))
from make_fonts import build_family  # noqa: E402

STARTER = Path(fd.__file__).resolve().parent / "starter_data"
HEX = "0123456789abcdef"


class Project:
    """A temporary copy of the starter with a licence and a second family."""

    def __init__(self, root: Path, *, mono_fs_type: int = 0, licence: str = "fonts/OFL.txt",
                 lato_advance: int | None = None):
        shutil.copytree(STARTER, root, dirs_exist_ok=True)
        if lato_advance is not None:  # a different file that also calls itself "Lato"
            build_family(root / "fonts", "Lato", advance=lato_advance)
        build_family(root / "mono", "Test Mono", advance=600, fs_type=mono_fs_type)
        text = (root / "diagram.toml").read_text(encoding="utf-8")
        text = text.replace('bold = "fonts/Lato-Bold.ttf"\n',
                            f'bold = "fonts/Lato-Bold.ttf"\nfont_license = "{licence}"\n')
        text += ('\n[fonts.mono]\nfamily = "Test Mono"\nregular = "mono/TestMono-Regular.ttf"\n'
                 'bold = "mono/TestMono-Bold.ttf"\n')
        (root / "diagram.toml").write_text(text, encoding="utf-8")
        self.root = root
        self.config = load_config(root / "diagram.toml")
        default = load_fonts(self.config)
        mono = self.config.fonts["mono"]
        self.fonts = Fonts(default.regular, default.bold, {
            ("mono", 400): load_face(mono.regular, family=mono.family, bold=False),
            ("mono", 700): load_face(mono.bold, family=mono.family, bold=True)})

    def faces(self, *keys: str) -> tuple[fd.Face, ...]:
        return fd.select_faces(self.config, self.fonts, keys or ("default",))


class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dsl-fd-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def project(self, name: str = "p", **options) -> Project:
        return Project(self.tmp / name, **options)


class AliasTest(unittest.TestCase):
    def test_alias_is_deterministic_and_content_addressed(self):
        a, b = "a" * 64, "b" * 64
        self.assertEqual(fd.face_alias(a, b), fd.face_alias(a, b))
        self.assertRegex(fd.face_alias(a, b), r"^dsl-[0-9a-f]{12}$")
        self.assertEqual(len({fd.face_alias(a, b), fd.face_alias(b, a),
                              fd.face_alias(a, a), fd.face_alias(b, b)}), 4)


class SelectionTest(TempCase):
    def test_used_font_keys_follow_resolved_text_roles(self):
        config = load_config(STARTER / "diagram.toml")
        registry = load_registry([], config)
        source = (STARTER / "starter.diagram").read_text(encoding="utf-8")
        styles = resolve(parse(source, "starter.diagram"), config, registry).styles
        looks = [*styles.elements.values(), *styles.messages.values()]
        self.assertEqual(fd.used_font_keys(looks), {"default"})
        self.assertEqual(fd.used_font_keys(()), {"default"})
        shape, edge = next(iter(styles.elements.values())), next(iter(styles.messages.values()))
        role, text = shape.texts[0]
        mono_shape = dataclasses.replace(shape, texts=((role, dataclasses.replace(text, font="mono")),))
        serif_edge = dataclasses.replace(edge, label=dataclasses.replace(edge.label, font="serif"))
        self.assertEqual(fd.used_font_keys([mono_shape, serif_edge]), {"mono", "serif"})

    def test_select_faces_order_spans_licence_and_measured_digests(self):
        project = self.project()
        faces = project.faces("mono", "default")
        self.assertEqual([(f.key, f.weight) for f in faces],
                         [("default", 400), ("default", 700), ("mono", 400), ("mono", 700)])
        default, mono = faces[0], faces[2]
        self.assertEqual(default.alias, faces[1].alias)
        self.assertNotEqual(default.alias, mono.alias)
        self.assertEqual(default.alias, fd.face_alias(project.fonts.regular.sha256,
                                                      project.fonts.bold.sha256))
        self.assertEqual((default.family, mono.family), ("Lato", "Test Mono"))
        self.assertEqual(default.sha256, hashlib.sha256(default.path.read_bytes()).hexdigest())
        self.assertEqual(default.license, project.root / "fonts" / "OFL.txt")
        self.assertIsNone(mono.license)
        self.assertEqual((default.span.line, faces[1].span.line), (4, 5))
        self.assertIsNotNone(mono.span)
        self.assertIsNotNone(default.license_span)
        self.assertEqual(project.faces("mono")[0].key, "mono")
        with self.assertRaises(KeyError):
            project.faces("nope")

    def test_two_projects_named_lato_with_different_files_get_two_aliases(self):
        first, second = self.project("one"), self.project("two", lato_advance=520)
        one, two = first.faces()[0], second.faces()[0]
        self.assertEqual((one.family, two.family), ("Lato", "Lato"))
        self.assertNotEqual(one.alias, two.alias)
        css = "\n".join(fd.face_css(fd.plan(p.faces(), FontDelivery.LINK, base=self.tmp))
                        for p in (first, second))
        self.assertEqual(css.count(f'"{one.alias}"'), 2)
        self.assertEqual(css.count(f'"{two.alias}"'), 2)


class UrlTest(unittest.TestCase):
    def test_relative_url_segments_are_percent_encoded(self):
        base = Path(tempfile.gettempdir()) / "site"
        cases = {
            base / "fonts" / "Lato-Regular.ttf": "fonts/Lato-Regular.ttf",
            base.parent / "shared" / "My Fonts" / "Läto Bold.ttf":
                "../shared/My%20Fonts/L%C3%A4to%20Bold.ttf",
            base / "a" / ".." / "f#1?.ttf": "f%231%3F.ttf",
        }
        for target, expected in cases.items():
            with self.subTest(expected):
                self.assertEqual(fd.relative_url(target, base), expected)
        self.assertEqual(fd.relative_url(base / "x.ttf", base / "a" / "b"), "../../x.ttf")

    @unittest.skipUnless(os.name == "nt", "drive letters are Windows-only")
    def test_relative_url_across_drives_is_none(self):
        here = Path(tempfile.gettempdir()).resolve().drive.upper()
        other = "Q:" if here != "Q:" else "R:"
        self.assertIsNone(fd.relative_url(Path(f"{other}\\fonts\\a.ttf"), Path(tempfile.gettempdir())))

    def test_page_relative_matches_sphinx(self):
        target = "_static/dsl-diagram/fonts/0123456789ab/Lato-Regular.ttf"
        expected = {"index.html": target, "a/b/page.html": "../../" + target,
                    "a/b/": "../../" + target, "": target, "a/": "../" + target,
                    "_static/x.html": "dsl-diagram/fonts/0123456789ab/Lato-Regular.ttf"}
        for page, url in expected.items():
            with self.subTest(page):
                self.assertEqual(fd.page_relative(page, target), url)
        try:
            from sphinx.util.osutil import relative_uri
        except ImportError:  # pragma: no cover - core-only environment
            return
        for page in [*expected, "a/b/c/d.html", "x/y/"]:
            self.assertEqual(fd.page_relative(page, target), relative_uri(page, target))


class CssTest(TempCase):
    def test_link_cli_block_has_one_rule_per_weight(self):
        project = self.project()
        delivery = fd.plan(project.faces(), FontDelivery.LINK, base=project.root)
        css = fd.face_css(delivery)
        self.assertEqual(css.count("@font-face"), 2)
        self.assertIn('url("fonts/Lato-Regular.ttf") format("truetype")', css)
        self.assertIn('url("fonts/Lato-Bold.ttf") format("truetype")', css)
        self.assertEqual(re.findall(r"font-weight:(\d+)", css), ["400", "700"])
        self.assertEqual(css.count("font-style:normal"), 2)
        self.assertEqual(set(re.findall(r'font-family:"([^"]+)"', css)), {project.faces()[0].alias})
        self.assertNotRegex(css, r"[<>&\\']")
        self.assertEqual(delivery.aliases, {"default": project.faces()[0].alias})
        self.assertEqual(css, fd.face_css(fd.plan(project.faces(), FontDelivery.LINK,
                                                  base=project.root)))

    def test_sphinx_link_resolves_at_visit_time(self):
        project = self.project()
        delivery = fd.plan(project.faces(), FontDelivery.LINK)
        self.assertEqual(delivery.sources, ())
        css = fd.face_css(delivery, page_uri="guide/deep/page.html")
        self.assertIn('url("../../_static/dsl-diagram/fonts/'
                      f'{project.faces()[0].sha256[:12]}/Lato-Regular.ttf")', css)
        with self.assertRaises(ValueError):
            fd.face_css(delivery)

    def test_name_mode_emits_nothing(self):
        project = self.project()
        delivery = fd.plan(project.faces(), FontDelivery.NAME, base=project.root)
        self.assertEqual((delivery.mode, delivery.faces, fd.face_css(delivery)),
                         (FontDelivery.NAME, (), ""))
        self.assertEqual(fd.face_css(fd.plan((), FontDelivery.LINK, base=project.root)), "")

    @unittest.skipUnless(os.name == "nt", "drive letters are Windows-only")
    def test_link_without_relative_path_downgrades_to_name_with_note(self):
        project = self.project()
        here = project.root.resolve().drive.upper()
        delivery = fd.plan(project.faces(), FontDelivery.LINK,
                           base=Path("Q:\\out" if here != "Q:" else "R:\\out"))
        self.assertEqual((delivery.mode, fd.face_css(delivery)), (FontDelivery.NAME, ""))
        self.assertEqual(len(delivery.notes), 1)

    def test_shared_alias_is_declared_once(self):
        project = self.project()
        faces = project.faces()
        twin = tuple(dataclasses.replace(face, key="twin") for face in faces)
        css = fd.face_css(fd.plan(faces + twin, FontDelivery.LINK, base=project.root))
        self.assertEqual(css.count("@font-face"), 2)

    def test_unsafe_source_is_refused(self):
        project = self.project()
        faces = project.faces()
        for source in ('a") ; x', "a b", "<x>", "a\\b"):
            with self.subTest(source), self.assertRaises(ValueError):
                fd.face_css(fd.DeliveryPlan(FontDelivery.LINK, faces, (source, source)))

    def test_embed_inlines_the_measured_bytes(self):
        project = self.project()
        faces = project.faces()
        css = fd.face_css(fd.plan(faces, FontDelivery.EMBED))
        sources = re.findall(r'url\("([^"]*)"\)', css)
        self.assertEqual(len(sources), 2)
        for face, source in zip(faces, sources):
            prefix = "data:font/ttf;base64,"
            self.assertTrue(source.startswith(prefix))
            data = base64.b64decode(source[len(prefix):])
            self.assertEqual(hashlib.sha256(data).hexdigest(), face.sha256)


class CheckTest(TempCase):
    def assertFont(self, raised: DiagramError, phrase: str, line: int | None = None):
        diagnostics = raised.exception.diagnostics
        self.assertTrue(diagnostics)
        self.assertTrue(all(d.code is Code.FONT for d in diagnostics))
        self.assertIn(phrase, str(raised.exception))
        if line is not None:
            self.assertIn(line, [d.span.line for d in diagnostics if d.span])

    def test_restricted_fstype_is_refused_for_link_and_embed_only(self):
        project = self.project(mono_fs_type=2)
        faces = project.faces("mono")
        self.assertEqual(faces[0].fs_type, 2)
        fd.check_faces(faces, FontDelivery.NAME)
        for mode in (FontDelivery.LINK, FontDelivery.EMBED):
            with self.subTest(mode), self.assertRaises(DiagramError) as raised:
                fd.check_faces(faces, mode)
            self.assertFont(raised, "restricted")
            self.assertTrue(all(d.span for d in raised.exception.diagnostics))
        fd.check_faces(project.faces("default"), FontDelivery.LINK)

    def test_unreadable_licence_is_reported_at_its_key(self):
        project = self.project(licence="fonts/MISSING.txt")
        with self.assertRaises(DiagramError) as raised:
            fd.check_faces(project.faces(), FontDelivery.LINK)
        self.assertFont(raised, "MISSING.txt", line=6)
        self.assertEqual(len(raised.exception.diagnostics), 1)


class CopyTest(TempCase):
    def test_copies_are_content_addressed_verified_and_idempotent(self):
        project = self.project()
        faces = project.faces("default", "mono")
        static = self.tmp / "out" / "_static"
        copied = fd.copy_faces(faces, static)
        self.assertEqual(set(copied), set(faces))
        for face, path in copied.items():
            self.assertEqual(path, static / "dsl-diagram" / "fonts" / face.sha256[:12] / face.path.name)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), face.sha256)
            self.assertEqual(fd.static_uri(face),
                             "_static/" + path.relative_to(static.parent / "_static").as_posix())
            if face.key == "default":
                self.assertEqual((path.parent / "OFL.txt").read_bytes(),
                                 (project.root / "fonts" / "OFL.txt").read_bytes())
        stamps = {p: p.stat().st_mtime_ns for p in copied.values()}
        self.assertEqual(fd.copy_faces(reversed(faces), static), copied)
        self.assertEqual({p: p.stat().st_mtime_ns for p in copied.values()}, stamps)
        self.assertEqual([p.name for p in static.rglob(".dsl-*")], [])

    def test_face_changed_after_measuring_is_refused(self):
        project = self.project()
        faces = project.faces()
        build_family(project.root / "fonts", "Lato", advance=530)
        with self.assertRaises(DiagramError) as raised:
            fd.copy_faces(faces, self.tmp / "_static")
        self.assertEqual(len(raised.exception.diagnostics), 2)
        self.assertIn("changed after it was measured", str(raised.exception))
        self.assertEqual({d.span.line for d in raised.exception.diagnostics}, {4, 5})
        with self.assertRaises(DiagramError):
            fd.plan(faces, FontDelivery.EMBED)

    def test_conflicting_licence_names_keep_both(self):
        project = self.project()
        face = project.faces()[0]
        other = self.tmp / "other" / "OFL.txt"
        other.parent.mkdir()
        other.write_text("another licence", encoding="utf-8")
        fd.copy_faces([face], self.tmp / "_static")
        fd.copy_faces([dataclasses.replace(face, license=other)], self.tmp / "_static")
        folder = self.tmp / "_static" / "dsl-diagram" / "fonts" / face.sha256[:12]
        names = sorted(p.name for p in folder.iterdir())
        digest = hashlib.sha256(other.read_bytes()).hexdigest()[:8]
        self.assertEqual(names, sorted(["Lato-Regular.ttf", "OFL.txt", f"OFL-{digest}.txt"]))


if __name__ == "__main__":
    unittest.main()
