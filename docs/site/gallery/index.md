(example-gallery)=
# Worked examples

Each example includes source, rendered output, a portable project file and a reproduction command. Use the [starter fonts](../quickstart.md#try-a-gallery-example) with the downloaded files.

(trace-an-exchange)=
## Messages and boundaries

::::{container} gallery-grid

:::{container} gallery-card

**[Width and wrapping — request and reply](core/starter.md)**

```{include} core/starter.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

Fit two labelled arrows into a narrow column.

:::

:::{container} gallery-card

**[Nested frames — cache lookup](core/cache.md)**

```{include} core/cache.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

Show which part of a service owns the cache.

:::

:::{container} gallery-card

**[Message kinds — order confirmation](core/order.md)**

```{include} core/order.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

Distinguish a request from a later notification.

:::

:::{container} gallery-card

**[Step numbering — data import](core/import.md)**

```{include} core/import.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

Read a sequence by following the step numbers.

:::

::::

(arrange-participants)=
## Placement and routing

::::{container} gallery-grid

:::{container} gallery-card

**[Placement constraints — document approval](core/approval.md)**

```{include} core/approval.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

Align a reviewer with the participant above.

:::

:::{container} gallery-card

**[Bypass routing — background job](core/job.md)**

```{include} core/job.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

Route a message past an unrelated participant.

:::

:::{container} gallery-card

**[Rows and stacks — library reservation](core/library.md)**

```{include} core/library.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

Keep the messages and change the arrangement.

:::

::::

(share-a-theme)=
## Kinds and styles

::::{container} gallery-grid

:::{container} gallery-card

**[Style overrides — build pipeline](theme/build.md)**

```{include} theme/build.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

Use colour and line weight to draw attention to an artifact.

:::

:::{container} gallery-card

**[Kind defaults — source package](theme/package.md)**

```{include} theme/package.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

See what the project defaults do without annotations.

:::

:::{container} gallery-card

**[Kind aliases — water testing](theme/lab.md)**

```{include} theme/lab.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

Give a box a name that belongs in a laboratory.

:::

::::

(follow-an-order)=
## Transit and inheritance

::::{container} gallery-grid

:::{container} gallery-card

**[Transit routing — warehouse pickup](warehouse/pickup.md)**

```{include} warehouse/pickup.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

Follow a parcel and its confirmation through a loading dock.

:::

:::{container} gallery-card

**[Inherited fills — customer returns](warehouse/returns.md)**

```{include} warehouse/returns.md
:start-after: <!-- preview -->
:end-before: <!-- /preview -->
```

Reuse the warehouse vocabulary for a return and a refund.

:::

::::

```{toctree}
:hidden:

core/starter
core/cache
core/order
core/import
core/approval
core/job
core/library
theme/build
theme/package
theme/lab
warehouse/pickup
warehouse/returns
```
