# Authoring a diagram

Start with the [starter](../README.md#render-your-first-diagram). Copy
the six files from [themed](examples/themed) directly into `demo/`,
beside `fonts/`. Keep `diagram.toml` for the original request and reply.
From the checkout root, select the second project explicitly.

```sh
uv run --locked dsl-diagram demo/styled.diagram --config demo/theme.toml --scheme-attribute data-theme --alt "Compile builds and publishes Release" -o demo/styled.svg
uv run --locked dsl-diagram demo/plain.diagram --config demo/theme.toml --mode light --alt "Fetch sources archives a source bundle" -o demo/plain.svg
uv run --locked dsl-diagram demo/lab.diagram --config demo/theme.toml --fonts embed --alt "The water lab tests a river water sample" -o demo/lab.svg
```

## Read a theme from the inside out

In [Build](examples/themed/styled.diagram), Compile is a `job` with a
description and literal type. Release is an `artifact` with only a title.
Both map to `box`. [theme.toml](examples/themed/theme.toml) makes jobs blue
and artifacts amber, with square corners on artifacts. The frame's
`@internal` adds a dashed outline and sets descendant node strokes to
1 px. Its message label is purple because both ends live in Build.

`@highlight` on Release wins with a 3 px red outline. The radius stays
zero. On the message the same style sets the shaft and head colours,
shaft width and 12 px head size. The label keeps the frame's colour.
Compare [Package](examples/themed/plain.diagram), which relies on kind
defaults alone, and [the water lab](examples/themed/lab.diagram), which
uses only the station, sample and call aliases.

To name the whole drawing, put `title "Release pipeline"` above the
`stage` line. The title wraps to the drawing's width. Use
[`[title]`](site/configuration/settings.md#diagram-title) in `theme.toml`
to change its size, colour or font. Keep the alt text in the CLI or
MyST directive.

To dash just the Build message, change it to
`compile --> output "publishes" @highlight`. The line uses a 7 px dash
and a 4 px gap. For a [custom pattern](site/styling/messages.md#dash-patterns),
set `dash = [6, 3]` under `[styles.highlight]`. Both `->` and `-->` keep
that pattern. Release also gets a dashed outline because it shares
`@highlight`.

To show an association, try `compile - output "Shared files" @highlight`.
The [line without a head](site/language/messages.md#lines-without-a-head)
keeps the space for the head. Use `--` to force a dashed line.
Restore the dashed publication arrow for the next example.

To explain the two uses of that style, add a [key](site/language/keys.md)
outside the frame. Put `key {` on its own line, then
`--> @highlight "Publication"` and `artifact @highlight "Release package"`
on separate lines. Close with `}` on the next line. The quoted labels
come last. The sample copies the first matching declaration, or uses
the kind and style outside all frames if nothing matches.

To [group the entries](site/language/keys.md#grouping-entries), put
`"Build" down {` above them and close the group before closing the key.
Add `"CI" "Continuous integration"` inside the group. The meaning lines
up with the sample labels. After the group, add a note on its own line,
`"Only successful builds publish packages."` Restore the original files
before continuing.

Append this to `demo/theme.toml` and rerun all three commands.

```toml
[role_styles.message.light]
label_backing = "#eef2f7"
```

Check behind “publishes”, “archives” and “tests” in light mode. Only paint
changes. Switch the forced Package render back to auto for comparison in
dark mode. Then add `title_size = 22` directly under `[kind_styles.job]`.
Remeasure Build and Package. The lab uses no job and stays the same size.
For a larger example compare [warehouse fulfilment](../tests/fixtures/acceptance/fulfilment.diagram)
and [returns](../tests/fixtures/acceptance/returns.diagram) with their
[shared settings](../tests/fixtures/acceptance/fulfilment.toml).

## Build the MyST page

With the original theme restored, build [page.md](examples/themed/page.md)
using its adjacent [conf.py](examples/themed/conf.py).

```sh
uv run --locked --extra sphinx sphinx-build -E -W --keep-going -b html demo site
```

Open `site/page.html`. On the HTML root set `data-theme` to `light` and
then `dark`, then remove it to follow the OS. This site overrides the
default attribute `data-dsl-color-scheme`. Use one scheme attribute on
the root. Nested opposing settings have no nearest-ancestor guarantee.
A fence with `:mode: dark` stays dark. An external image cannot see the
page attribute. For a portable image embed faces if their licence permits.
At high zoom, tab to the figure and scroll sideways. Check the text and
arrow direction in both modes and use words or dash patterns as well as
colour to distinguish important steps.

## Move an existing site

- Inventory registrars, provider packages, CSS, Graphviz users, incoming
  links, previews and tests. Save a rollback patch and the current lock.
  Use a disposable copy. Check redistribution rights before adoption.
  This checkout supplies a font licence and no project licence.
- For a candidate rehearsal, [build a wheel](handbook/changes.md#update-dependencies-and-check-the-package) and put it in the copy's
  `vendor/`. From that site's root, use the actual wheel filename in
  place of `candidate.whl`. Keep the source path relative. Relocate
  the copy and sync again.

```sh
uv add "./vendor/candidate.whl[sphinx]"
uv sync --locked
```

- Separately, in a clean uv consumer, this immutable Git pin exercises
  the **old starter only**. Relocate the whole project before sync.
  A theming rollout needs its own accessible, verified commit and lock.

```sh
uv add --no-sync "dsl-diagram[sphinx] @ git+https://github.com/Leckatall/DslDiagramGenerator@9e38107c92ab82d02ead157d7681f94ab005cd91"
uv lock
uv sync --locked
uv run --locked python -m dsl_diagram.starter demo
```

- Keep `myst_parser` and exactly one `diagram` registrar,
  `dsl_diagram.sphinx`. Remove the old directive and its CSS. No
  MyST fence alias is needed. Set `diagram_config` relative to the
  configuration directory and `diagram_providers = ["elbow"]` only
  for trusted installed providers. Move selector colours to role, kind
  and named styles. Set the site attribute in the host.
- If `title` names a frame kind, keep the opening `{` on its line.
  Without it, `title "Build"` is a diagram title and the closing brace
  can be unmatched.
- Check existing message styles for `dash`. Earlier versions ignored it
  on messages. To keep a pattern on boxes alone, move it to a node style.
- Keep IDs and relationship order. Strip `#` and `//` comments. Use
  `a = job "Compile" type "Job"` when there is no description.
  `type "[Job]"` includes the brackets. After a description either a
  third string or `type "Job"` works. Put layer names in named styles.
  Replace empty description placeholders with the keyword form.
- Fold a reply into its call with `returns "Rows"` after the label when
  the reply comes straight back. This removes an arrow and renumbers
  the later messages. Keep a separate reply if other steps come first.
- Replace a vertical transit with a turn. In a copy of the starter add
  `gateway = "elbow.transit"` under `[kinds]` and enable elbow in the host.
  Place Browser beside the gateway and Orders below it. Preserve the
  two labels and verify a single terminal head for each.

```text
group "Edge" across {
    browser = component "Browser"
    gw = gateway "API gateway" "Public"
}
orders = component "Orders" "Accepts purchases" type "Service"
orders under gw
browser -> orders "POST /orders" via gw
orders -> browser "201 Created" notification via gw
```

### Translate a vocabulary

Use the middle column in `[kinds]`. Put the adjustments under
`[kind_styles.<alias>]` or the indicated named style. These are
starting values for a migration. Check fit with your actual text.

| Old kind | Provider | Adjustment |
| --- | --- | --- |
| `component`, `system` | `box` | Set `radius = 10`. Try title, description and type sizes of 17, 16 and 13 px respectively. Content determines the minimum box. |
| `person`, `storage` | `box` | Use distinct fills and type text. The human and cylinder silhouettes are lost. |
| `port` | `elbow.transit` | Keep the subtitle. Use a supported pair of sides. |
| `layer` | `frame` | Use `layer "App" @app {` with descendant colours. Round 1.8 px to 2 and set `dash = "solid"`. |
| `boundary` | `frame` | Put the qualifier in the heading. Set `dash = [8, 5]`. |
| `group` | `frame` | Use `stroke_width = 1` for a thin border. |
| `call` | `solid` | Use `head_size = 12` for a formerly 13 × 11 head. |
| `notification` | `dashed` | Set `dash = [6, 4]`. |
| `dependency` | `solid` | Set `stroke_width = 1`. |
| `implements` | `dashed` | Set `head_style = "hollow"`, `head_size = 12` and `stroke_width = 2`. |

### Replace alignment instructions

| Intent | Rewrite |
| --- | --- |
| `align a b` or LR | Put both in an `across` frame. Connect adjacent slots at direct leaves or members of a `down` stack. |
| Sibling containers | Wrap both in `across` and keep their nested groups. |
| Same column or TB | Use the default `down` order, caller first, or `child under anchor` for a later root item. |
| BT or RL | Reverse declarations in the corresponding layout. Keep the arrows. |
| Anchor an across row | Leave it centred or anchor the first leaf of a surrounding down stack with a direct leaf first. |

### Three ways to arrange the same seven messages

Start each edit from [Opening Explorer](examples/opening.diagram).
Keep the message lines unchanged. With [chess.toml](examples/chess.toml),
the recorded Arial pair, elbow, numbering and a 693 px cap, the
candidate at `739c884` gave these sizes.

| Arrangement | Change | Result |
| --- | --- | --- |
| App above its consumers | Keep App across and both `under` statements. Presentation and Data share the second row. | 692 × 755 |
| Named UI subgroup | Rename Sessions to UI. Keep the two components stacked inside that group in the across App. | 692 × 755 |
| Presentation first | Move lines 9–12 above App, add `across` to Presentation and drop both `under` lines. Leave App centred and Data last. | 650 × 832 |

See [placement](spec.md#c-rows-and-columns) and the
[verified width fix](../README.md#fit-one-diagram). Replace a Graphviz-only
test with render assertions, strict HTML, a broken fence and recovery.
Check test discovery and execution, links and previews before retiring
dependencies. Link an authoring page from the site.

For scratch development replace a pin with an editable dependency
(`../generator` is the checkout). A transient overlay can leave the
installed distribution in use. Confirm the printed path. In a fresh
process check the [render stamp](handbook/output.md), then verify a
visible incremental change after same-version code, config and face
edits. Recover with a fresh environment and output directory.

```sh
uv add --editable "../generator[sphinx]"
uv run --locked python -c "import dsl_diagram; print(dsl_diagram.__file__)"
uv run --locked sphinx-build -E -W --keep-going -b html docs out
```

To roll back, restore dependencies, lock, configuration, CSS, tests and
pages together. Sync the restored lock and rebuild from scratch.
For failures see [diagnostics](examples/errors.md) and [provider migration](handbook/providers.md).
