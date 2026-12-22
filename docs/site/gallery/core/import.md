(data-import)=
# Step numbering — data import

The three frames run from top to bottom. [Message numbering](../../language/numbering.md), turned on with `:numbered:`, records the forward steps and the two replies in source order.

<!-- preview -->

```{diagram}
:alt: A CSV upload passes through a row checker to a loader. The count goes back to the checker and a summary reaches the form.
:numbered:

group "Receive" {
    upload = component "Upload form" "Accepts a CSV file"
}
group "Validate" {
    checker = component "Row checker" "Rejects malformed rows"
}
group "Store" {
    loader = component "Loader" "Writes rows in batches"
}
upload -> checker "Sends rows"
checker -> loader "Passes valid rows"
loader -> checker "Row count" notification
checker -> upload "Shows summary" notification
```

<!-- /preview -->

Read steps 1 and 2 to follow the rows. Steps 3 and 4 tell you where
the row count goes. Each group contains a single component, leaving room
for a description of what that stage does.

## Source

```{literalinclude} import.diagram
:language: text
```

## Render it locally

Save {download}`import.diagram <import.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example).

```sh
uv run --locked --extra sphinx dsl-diagram gallery/import.diagram --config gallery/portable.toml --numbered --alt "A CSV upload passes through a row checker to a loader. The count goes back to the checker and a summary reaches the form." -o gallery/import.svg
```

<span id="try-one-change"></span>

## Reverse the last two messages

Swap the last two message lines. The summary now comes before the row
count. The stages stay in the same order. This is a useful way to spot
an accidental change in the story when reviewing a diff.

See how [a library diagram changes orientation](library.md).
