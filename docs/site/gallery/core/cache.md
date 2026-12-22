(cache-lookup)=
# Nested frames — cache lookup

The [inner frame](../../layout/nesting.md) adds a boundary around Price cache. Both messages cross that boundary without changing endpoints.

<!-- preview -->

```{diagram}
:alt: A product page requests a price from a cache inside the cache service and receives the cached value.

group "Storefront" across {
    page = component "Product page"
    group "Cache service" {
        cache = component "Price cache"
    }
}
page -> cache "Looks up price"
cache -> page "Cached price" notification
```

<!-- /preview -->

Both arrows meet Price cache. The surrounding Cache service supplies a
heading and a boundary. There is no message addressed to the group.

## Source

```{literalinclude} cache.diagram
:language: text
```

## Remove the inner group

```{diagram}
:alt: Product page and Price cache exchange the same messages as peers in Storefront.

group "Storefront" across {
    page = component "Product page"
    cache = component "Price cache"
}
page -> cache "Looks up price"
cache -> page "Cached price" notification
```

```{literalinclude} cache-flat.diagram
:language: text
```

{download}`Download cache-flat.diagram <cache-flat.diagram>`

The flat version measures 370 × 160. The extra boundary brings it to
402 × 216. Compare the final two lines of the sources. Neither needs to
change when the cache moves. To render the flat version, substitute
`cache-flat.diagram` for `cache.diagram` below.

## Render it locally

Save {download}`cache.diagram <cache.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example).

```sh
uv run --locked --extra sphinx dsl-diagram gallery/cache.diagram --config gallery/portable.toml --alt "A product page requests a price from a cache inside the cache service and receives the cached value." -o gallery/cache.svg
```

<span id="try-one-change"></span>

## Change the node title

Change just the visible title `Price cache` to `Local prices`. Leave
`cache` alone. The references still resolve because they use the ID.

See [the cross-interface example](../../tutorials.md#draw-the-service-boundary).
