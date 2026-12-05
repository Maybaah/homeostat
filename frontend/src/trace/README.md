# Trace API for views

Import everything from `@/trace`. Nothing here needs props from the Processes view.

```tsx
import { CausalChain, openTrace, traceHref, useOpenTrace, useCausalChain } from "@/trace";

// 1. Jump to the trace explorer with this event selected and its causal chain drawn.
const open = useOpenTrace();              // inside a component (preferred)
<button onClick={() => open(output.reasonTraceId)}>Why?</button>
openTrace(traceId);                       // anywhere, no hook needed
<Link to={traceHref(traceId)}>Why?</Link> // "/processes?trace=<id>"

// 2. Draw the chain inline ("why is it like this?").
<CausalChain traceId={output.reasonTraceId} density="compact" effects={false} className="h-48" />

// 3. Only the data.
const chain = useCausalChain(traceId);    // { root, nodes, links, reachesSense, missing, truncated } | null
```

## `<CausalChain>`

| Prop | Default | |
| --- | --- | --- |
| `traceId` | required | Root event id (`TraceEvent.id`, `RoomOutput.reasonTraceId`, `ComfortDecision.traceId`, ...). `null` shows a hint. |
| `density` | `"full"` | `"compact"` uses smaller cards (12.5 x 4.75 rem) for side panels. |
| `fit` | `false` | Size the cards so up to six steps fit the container width. |
| `effects` | `true` | Also draw what the event caused (forward links found in the buffer). |
| `selectedId` | | Highlights one step. |
| `onSelect` | opens the explorer | Called with the clicked `TraceEvent`. |
| `className` | | Give it a height; it scrolls inside itself and centres the root. |

Left to right: raw signal, every step in between, the root event (ink outline), then its effects. Each card shows
the stage mark, twin time, latency, source badge, title, module, room and person, and up to three data values. A
state that only cites its own previous update (presence belief after belief) is drawn once, dashed, with the number
of earlier updates. Events that left the buffer are fetched from `GET /engine/trace/{id}/chain`.

## Other exports

- `<TraceExplorer selectedId onSelect onOpenModule />`: the filterable live list with the chain and a step inspector (used by Processes).
- `moduleHref(moduleId)`: `/processes?module=<id>` opens that module's card on the pipeline map.
- `useTraceBuffer()`: the last 4000 trace events, oldest first, updated at most 5 times a second (the store keeps 400).
- `getTraceEvent(id)`, `onTraceArrival(fn)` (called for each batch of live events), `traceTotals()`.
- `dataFacts(event.data, limit)`: the short key and value pairs shown on a card.
- `nearestSense(event, getTraceEvent)`: the closest `sense` ancestor, or `null`.

## Deep links into Processes

`/processes?trace=<id>` (explorer with the chain), `/processes?tab=trace` (explorer), `/processes?module=<id>`
(pipeline map with the module panel).
