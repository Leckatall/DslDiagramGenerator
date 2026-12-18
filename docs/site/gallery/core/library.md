(library-reservation)=
# Rows and stacks — library reservation

The first layout combines an [across frame](../../layout/across.md) with a placement constraint. The second stacks the same participants. Message order stays fixed.

<!-- preview -->

```{diagram}
:alt: A member reserves a book through the loans desk. The catalogue places a hold and the desk tells the member when to collect it.

group "Library" across {
    member = component "Member" type "Card holder"
    desk = component "Loans desk"
}
catalogue = component "Catalogue" type "Database"
catalogue under desk
member -> desk "Reserves a book"
desk -> catalogue "Places hold"
catalogue -> desk "Hold placed" notification
desk -> member "Ready to collect" notification
```

<!-- /preview -->

The first and last messages cross the counter. The two in the middle
connect the desk to the catalogue. That makes the distinction between
customer service and record keeping visible.

## Source

```{literalinclude} library.diagram
:language: text
```

## Stack the participants

```{diagram}
:alt: The member, desk and catalogue form a single vertical sequence for the same reservation.

group "Library" {
    member = component "Member" type "Card holder"
    desk = component "Loans desk"
}
catalogue = component "Catalogue" type "Database"
member -> desk "Reserves a book"
desk -> catalogue "Places hold"
catalogue -> desk "Hold placed" notification
desk -> member "Ready to collect" notification
```

```{literalinclude} library-alt.diagram
:language: text
```

{download}`Download library-alt.diagram <library-alt.diagram>`

Dropping `across` stacks the two people in Library. Remove the `under`
line too, and the catalogue follows the group. The drawing changes from
388 × 320 to 234 × 376. The four messages stay in order. Use
`library-alt.diagram` in the command below for this version.

## Render it locally

Save {download}`library.diagram <library.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example).

```sh
uv run --locked --extra sphinx dsl-diagram gallery/library.diagram --config gallery/portable.toml --alt "A member reserves a book through the loans desk. The catalogue places a hold and the desk tells the member when to collect it." -o gallery/library.svg
```

<span id="try-one-change"></span>

## Compare the width limits

Add `--width 300` to each render. The first layout needs 388 px and
reports `WIDTH` with an 88 px shortfall. The stacked version fits at
234 × 376 px without changing any labels.

For another way to save space, [wrap the labels](starter.md).
