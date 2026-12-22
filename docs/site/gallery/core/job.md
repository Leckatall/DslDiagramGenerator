(background-job)=
# Bypass routing — background job

Both [bypass routes](../../routing/bypass.md) join Scheduler and Cleanup job. Orders API lies between the endpoints in declaration order.

<!-- preview -->

```{diagram}
:alt: The scheduler starts a cleanup job at two in the morning. The job reports the number of rows removed, bypassing the Orders API.

group "Shop server" {
    scheduler = component "Scheduler" type "Cron"
    api = component "Orders API" "Serves customers"
    cleanup = component "Cleanup job" "Deletes expired baskets"
}
scheduler -> cleanup "Starts at 02:00"
cleanup -> scheduler "Rows removed" notification
```

<!-- /preview -->

Trace the endpoints. Both arrows pass the API and neither ends there.
Scheduler and Cleanup job are direct children of the same vertical group,
which leaves room at the side for the two routes.

## Source

```{literalinclude} job.diagram
:language: text
```

## Render it locally

Save {download}`job.diagram <job.diagram>` and
{download}`portable.toml <portable.toml>` beside the fonts in your
[gallery folder](../../quickstart.md#try-a-gallery-example).

```sh
uv run --locked --extra sphinx dsl-diagram gallery/job.diagram --config gallery/portable.toml --alt "The scheduler starts a cleanup job at two in the morning. The job reports the number of rows removed, bypassing the Orders API." -o gallery/job.svg
```

<span id="try-one-change"></span>

## Make the endpoints adjacent

Move the Orders API declaration below the cleanup declaration.
The scheduler and cleanup job are now adjacent. Both routes run straight
between them. The drawing changes from 306 × 344 to 269 × 364 px.

See [limits on bypass routes](../../routing/limits.md).
