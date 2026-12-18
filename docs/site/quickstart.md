(your-first-diagram)=
# Installation and first render

Use Python 3.11 or newer and [uv](https://docs.astral.sh/uv/getting-started/installation/). From the root of a [checkout](https://github.com/Leckatall/DslDiagramGenerator), install the locked dependencies with the Sphinx extra. Set `UV_PROJECT_ENVIRONMENT` to a fresh directory first if your existing `.venv` contains unrelated packages.

```sh
uv sync --locked --extra sphinx
```

## Create a project

Create a folder called `demo` with the starter. It refuses to overwrite existing files.

```sh
uv run --locked --extra sphinx python -m dsl_diagram.starter demo
```

Open `demo/starter.diagram`. The first six lines describe the participants.
The last two say what happens between them.

```{literalinclude} gallery/core/starter.diagram
:language: text
```

The name on the left of `=` is how other lines refer to a participant.
The quoted name is what the reader sees. The project settings in
`demo/diagram.toml` give Server its highlighted border and make the reply
dashed. The `fonts/` folder contains the two Lato faces used to measure
and draw every label.

## Render it

Run this from the same checkout root. The alternative text gives the
meaning of the exchange to someone who cannot see the arrows.

```sh
uv run --locked --extra sphinx dsl-diagram demo/starter.diagram --alt "Client sends a request to Server, which returns the result." -o demo/starter.svg
```

Open `demo/starter.svg` in a browser. You should see this 382 × 216 drawing.

```{diagram}
:alt: Client sends a request to Server, which returns the result.

group "Starter" across {
    client = component "Client"
    group "Service" {
        server = component "Server" @highlight
    }
}
client -> server "Sends request"
server -> client "Returns result" notification
```

(make-the-exchange-yours)=
## Change a title or label

In `demo/starter.diagram`, change `"Server"` to `"Catalogue"` and
`"Sends request"` to `"Finds a book"`. Keep the lower-case identifier
`server` in all three places. Run the render command again with an updated
`--alt` description. The box now reads **Catalogue** and both arrows
still meet it. Try removing `@highlight` to see which part of the style
came from the annotation.

File output links to the fonts by default. Keep the SVG and its fonts
together when moving it, or add `--fonts embed` for a single SVG.
Keep the licence and source notes with redistributed fonts.

(try-a-gallery-example)=
## Reproduce a worked example

1. Create a fresh project with the starter command, using `gallery` in
   place of `demo`. Do this once.
2. On a [gallery page](gallery/index.md), save its `.diagram` file and
   `portable.toml` in `gallery/`, beside the `fonts/` directory.
3. Run the command on that page from the checkout root. When switching
   examples, replace `portable.toml` with the matching project settings.

These commands keep the docs environment installed. If you only want
the command-line tool or Python library, omit `--extra sphinx`.
