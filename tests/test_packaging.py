"""Offline distribution checks. Run from a Git checkout with a warm uv cache.

    uv run --locked python tests/test_packaging.py 3.13 3.11

The default is the invoking Python version. Only the explicit script invocation
builds archives and creates environments. The input is the committed tree.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def run(*args, cwd: Path) -> None:
    env = os.environ.copy()
    env.pop("VIRTUAL_ENV", None)
    env.pop("PYTHONPATH", None)
    subprocess.run(args, cwd=cwd, env=env, check=True)


def contents(wheel: Path) -> set[str]:
    with zipfile.ZipFile(wheel) as archive:
        return set(archive.namelist())


def build(root: Path) -> tuple[Path, Path]:
    """Build both formats, then rebuild the wheel from the sdist."""
    source = root / "source"
    run("git", "archive", "--output", root / "tree.zip", "HEAD", cwd=ROOT)
    with zipfile.ZipFile(root / "tree.zip") as archive:
        archive.extractall(source)
    run("uv", "export", "--quiet", "--offline", "--frozen", "--extra", "sphinx",
        "--no-emit-project", "--no-hashes", "--output-file", root / "constraints.txt", cwd=source)
    dist = root / "dist"
    run("uv", "build", "--offline", "--quiet", "--out-dir", dist, cwd=source)
    wheel, = dist.glob("*.whl")
    sdist, = dist.glob("*.tar.gz")
    run("uv", "build", "--offline", "--quiet", "--wheel", sdist, "--out-dir", root / "rebuilt", cwd=root)
    rebuilt, = (root / "rebuilt").glob("*.whl")
    assert contents(wheel) == contents(rebuilt)
    expected = {f"dsl_diagram/{p.name}" for p in (source / "dsl_diagram").glob("*.py")}
    expected.update("dsl_diagram/starter_data/" + name for name in (
        "diagram.toml", "starter.diagram", "fonts/Lato-Regular.ttf", "fonts/Lato-Bold.ttf",
        "fonts/OFL.txt", "fonts/SOURCE.txt",
    ))
    with tarfile.open(sdist) as archive:
        files = {m.name.split("/", 1)[1] for m in archive.getmembers() if m.isfile()}
    for names in (contents(wheel), files):
        assert not any(n.startswith((".plans/", ".discussions/", ".worktrees/")) for n in names)
        packaged = {n for n in names if n.startswith("dsl_diagram/")}
        assert expected == packaged, expected ^ packaged
    print(wheel.name, sdist.name, len(expected), "package files", flush=True)
    return wheel, source / "tests/fixtures/provider_pkg"


def install(root: Path, version: str, wheel: Path, fixture: Path, profile: str) -> None:
    directory = root / f"{version}-{profile}"
    run("uv", "venv", "--quiet", "--offline", "--python", version, directory, cwd=root)
    scripts = directory / ("Scripts" if os.name == "nt" else "bin")
    python = scripts / ("python.exe" if os.name == "nt" else "python")
    dep = str(wheel) + ("[sphinx]" if profile == "sphinx" else "")
    run("uv", "pip", "install", "--quiet", "--offline", "--python", python,
        "--constraint", "constraints.txt", dep, fixture, cwd=root)
    run(python, "-I", "-m", "dsl_diagram.starter", "demo", cwd=directory)
    cli = scripts / ("dsl-diagram.exe" if os.name == "nt" else "dsl-diagram")
    run(cli, "demo/starter.diagram", "--alt", "A client and server", "--config",
        "demo/diagram.toml", "-o", "starter.svg", cwd=directory)
    run(python, "-I", Path(__file__).resolve(), "--installed", profile, cwd=directory)


def installed(profile: str) -> None:
    """This process imports only from the newly installed environment."""
    import dsl_diagram as d

    assert Path(d.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
    assert d.__version__ == importlib.metadata.version("dsl-diagram")
    assert "Server" in Path("starter.svg").read_text(encoding="utf-8")
    demo = Path("demo")
    config = demo / "diagram.toml"
    base = config.read_text(encoding="utf-8").replace("width = 480", "width = 693")
    body = ('group "Edge" across {\n  a = component "Client"\n  gw = gateway "Gateway"\n}\n'
            'b = component "Service"\nb under gw\na -> b "Request" via gw\n'
            'b -> a "Reply" notification via gw\n')
    entries = ("elbow", "legacy_gateway", "rich_gateway", "broken_api", "broken_factory", "broken_capabilities")
    for name in entries:
        config.write_text(base.replace("[kinds]", f'[kinds]\ngateway = "{name}.transit"'), encoding="utf-8")
        text = body.replace('"Gateway"', '"Gateway" "Public"') if name == "rich_gateway" else body
        try:
            result = d.render(text, config=config, providers=[name], alt="Two messages")
        except d.DiagramError as err:
            assert name.startswith("broken_") and err.diagnostics[0].code.value == "PROVIDER", err
            assert name in str(err), err
        else:
            assert not name.startswith("broken_"), name
            if name == "elbow":
                baseline = result.geometry.geometry_key()
            elif name == "legacy_gateway":
                assert result.geometry.geometry_key() == baseline
            else:
                assert "Public" in result.svg
    print(sys.version.split()[0], profile, d.__file__, flush=True)
    if profile == "core":
        assert importlib.util.find_spec("sphinx") is None
        try:
            import dsl_diagram.sphinx
        except ImportError as err:
            assert "dsl-diagram[sphinx]" in str(err)
        else:
            raise AssertionError("core installation unexpectedly included Sphinx")
        return

    from dsl_diagram.sphinx import render_stamp

    for name, version, fingerprint in render_stamp(entries):
        if name in entries[1:]:
            assert version == "dsl-diagram-gateway-fixtures==0.0.0" and fingerprint, (name, version, fingerprint)
    config.write_text(base, encoding="utf-8")
    (demo / "conf.py").write_text('extensions = ["dsl_diagram.sphinx"]\ndiagram_config = "diagram.toml"\n',
                                  encoding="utf-8")
    source = (demo / "starter.diagram").read_text(encoding="utf-8")
    figure = ".. diagram::\n   :alt: Client and server\n\n" + "".join(
        f"   {line}\n" for line in source.splitlines())
    (demo / "index.rst").write_text("Home\n====\n\n.. toctree::\n\n   a/b/child\n\n" + figure, encoding="utf-8")
    (demo / "a/b").mkdir(parents=True)
    (demo / "a/b/child.rst").write_text("Child\n=====\n\n" + figure, encoding="utf-8")
    run(sys.executable, "-I", "-m", "sphinx", "-W", "-q", "-b", "html", "demo", "html", cwd=Path.cwd())
    faces = list(Path("html/_static/dsl-diagram").rglob("*.ttf"))
    assert {p.read_bytes() for p in faces} == {p.read_bytes() for p in (demo / "fonts").glob("*.ttf")}
    for page in (Path("html/index.html"), Path("html/a/b/child.html")):
        html = page.read_text(encoding="utf-8")
        assert "Server" in html
        for face in faces:
            assert Path(os.path.relpath(face, page.parent)).as_posix() in html


if __name__ == "__main__":
    if sys.argv[1:2] == ["--installed"]:
        installed(sys.argv[2])
    else:
        with tempfile.TemporaryDirectory(prefix="diagram packages ") as tmp:
            root = Path(tmp)
            wheel, fixture = build(root)
            for version in sys.argv[1:] or [f"{sys.version_info.major}.{sys.version_info.minor}"]:
                for profile in ("core", "sphinx"):
                    install(root, version, wheel, fixture, profile)
