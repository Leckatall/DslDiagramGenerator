"""Check the published sketches with Python 3.11+. No generator or font installation needed."""
import json
import math
import tomllib
import xml.etree.ElementTree as ET
from itertools import combinations, pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
METRICS = json.loads((HERE / "metrics.json").read_text())
SIZES = {"opening": (692, 760), "long": (691, 780), "shared": (366, 544),
         "board-move": (316, 456), "pair": (339, 216), "flat": (307, 160), "build": (208, 172)}


def read(name):
    return (HERE / name).read_text(encoding="utf-8")


def bounds(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def separate(a, b):
    return any(a[i+2] < b[i] or b[i+2] < a[i] for i in (0, 1))


def inside(a, b):
    return all(b[i] <= a[i] and a[i+2] <= b[i+2] for i in (0, 1))


def points(element):
    return [tuple(map(int, p.split(","))) for p in element.get("points").split()]


def on_boundary(point, box):
    x, y = point
    l, t, r, b = box
    return (x in (l, r) and t < y < b) or (y in (t, b) and l < x < r)


def check(name):
    config = tomllib.loads(read("build.toml" if name == "build" else "chess.toml"))
    faces = ("consola", "consolab") if name == "build" else ("arial", "arialbd")
    source = read(("opening" if name == "long" else name) + ".diagram")
    if name == "long":
        source = source.replace("Announces position", "Announces a new position")
    messages = [line for line in source.splitlines() if " -> " in line]
    # Each element in these small fixtures has a distinct, unescaped title.
    names = {line.split()[0]: line.split('"')[1]
             for line in source.splitlines() if " = " in line}
    root = ET.fromstring(read(name + ".svg"))
    for element in root.iter():
        element.tag = element.tag.split("}")[-1]
    w, h = int(root.get("width")), int(root.get("height"))
    assert (w, h) == SIZES[name] and w <= config["width"]

    def text_box(element, bold=False):
        face = METRICS[faces[bold]]
        size = config["title_px" if bold else "label_px"]
        units = sum(face["advances"][-1 if c == "→" else ord(c)-32] for c in element.text)
        width = math.ceil(units * size / face["em"])
        x, y = int(element.get("x")), int(element.get("y"))
        if element.get("text-anchor") == "middle":
            x -= width / 2
        y -= 16 if bold else 15
        return x, y, x+width, y+20

    obstacles, frames, labels, paths = [], [], [], []
    boxes, titles = {}, []
    for r, title in zip(root.findall("rect[@class]"), root.findall("text"), strict=True):
        x, y, dx, dy = (int(r.get(key)) for key in ("x", "y", "width", "height"))
        box = x-1, y-1, x+dx+1, y+dy+1
        boxes[title.text] = box
        titles.append(text_box(title, True))
        assert inside(titles[-1], box) and inside(box, (0, 0, w, h))
        if r.get("class") == "box":
            obstacles.append(box)
        else:
            frames.append(box)
    assert all(separate(a, b) for a, b in combinations(obstacles, 2))
    assert set(names.values()) <= boxes.keys()
    for n, (line, group) in enumerate(zip(messages, root.findall("g"), strict=True), 1):
        assert int(group.get("data-edge")) == n
        sender, _, receiver, tail = line.split(maxsplit=3)
        message, end = json.JSONDecoder().raw_decode(tail)
        if name in ("opening", "long", "board-move"):
            message = f"{n}. {message}"
        spans = group.findall("text/tspan")
        actual = " ".join(s.text for s in spans).replace(" (", "(")
        assert actual == message, (actual, message)
        label = bounds(p for t in spans for p in (text_box(t)[:2], text_box(t)[2:]))
        assert inside(label, (0, 0, w, h))
        assert all(separate(label, f) or inside(label, f) for f in frames)
        labels.append(label)
        shaft, = group.findall("polyline")
        head, = group.findall("polygon")
        assert (shaft.get("class") == "notice") == (" notification" in line)
        path = points(shaft)
        path[-1] = points(head)[0]
        assert on_boundary(path[0], boxes[names[sender]])
        assert on_boundary(path[-1], boxes[names[receiver]])
        if " via " in tail[end:]:
            port = boxes[names[tail.split()[-1]]]
            assert len(path) == 3
            x, y = path[1]
            assert port[0] < x < port[2] and port[1]+40 < y < port[3]
        segments = [bounds(pair) for pair in pairwise(path)]
        first = segments[0]
        axis = int(first[0] == first[2])
        assert first[axis] <= label[axis] < label[axis+2] <= first[axis+2]
        for segment in segments:
            x, y, right, bottom = segment
            assert (x == right) != (y == bottom)
            for l, t, r, b in obstacles:
                assert right <= l or x >= r or bottom <= t or y >= b
        paths.append(segments + [bounds(points(head))])
    assert all(separate(a, b) for a, b in combinations(labels + titles, 2))
    assert all(separate(a, b) for a in labels for b in obstacles)
    assert all(separate(a, b) for path in paths for a in path for b in labels + titles)
    assert all(separate(a, b) for p, q in combinations(paths, 2) for a in p for b in q)
    print(f"{name} {w} x {h}, {len(paths)} routes")
    ids = [e.get("id") for e in root.iter() if e.get("id")]
    assert len(ids) == len(set(ids)) and root.get("aria-labelledby") in ids
    return set(ids)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so assertions are enabled")
    ids = set()
    for name in SIZES:
        current = check(name)
        assert not ids.intersection(current)
        ids.update(current)
    blocks = read("page.md").split("```{diagram}\n")[1:]
    for block, name in zip(blocks, ("opening", "pair"), strict=True):
        body = block.split("\n\n", 1)[1].split("\n```", 1)[0]
        assert body == read(name + ".diagram").rstrip()
