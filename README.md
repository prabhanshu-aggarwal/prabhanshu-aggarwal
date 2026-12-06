# Prabhanshu Aggarwal

**Senior AI Developer · Toronto, Canada**

I build retrieval-augmented generation applications, Python APIs, and streaming data pipelines. My background in test automation shapes how I work: I care about what happens when a model retrieves the wrong source or a service receives the same event twice.

![Animated Toronto skyline at dusk with the CN Tower, seen across Lake Ontario. Three small teal signals travel in from the left along the waterfront, and each one lights a window and casts a short reflection on the water. A fourth signal with an amber outline then returns along the same route to a window that is already lit; the window stays exactly as it was.](assets/toronto-stream.gif)

Each event lights a window in Toronto's skyline. Watch the amber event return to a window that's already lit.  
[See how the skyline handles duplicate events](scripts/render_skyline.py)

![A terminal-style strip that types out what I work on: retrieval-augmented generation, Python APIs with FastAPI, streaming data with Kafka and PySpark, Delta Lake on Databricks, and test automation applied to AI.](assets/typing.svg)

![](assets/divider.svg)

## About

![An ID card for Prabhanshu Aggarwal, Senior AI Developer in Toronto, Canada, with an MSc in Computer Science from Western University, swinging on a lanyard. Beside it are cards for four public GitHub projects: glyphroom, OpenCV, Automated_Dino_game and Data_Structure_and_Algo.](assets/about.svg)

**Public projects:** [glyphroom](https://github.com/prabhanshu-aggarwal/glyphroom) ([live demo](https://glyphroom.vercel.app)) · [OpenCV](https://github.com/prabhanshu-aggarwal/OpenCV) · [Automated_Dino_game](https://github.com/prabhanshu-aggarwal/Automated_Dino_game) · [Data_Structure_and_Algo](https://github.com/prabhanshu-aggarwal/Data_Structure_and_Algo)

## Engineering background

- **AI and backend:** retrieval-augmented generation, Python, and FastAPI.
- **Data engineering:** streaming with Kafka and PySpark, and working with Delta Lake on Databricks.
- **Teaching:** supported 100+ students as a Python teaching assistant at Western University, where I earned my MSc in Computer Science.

![Engineering stack. AI and backend: retrieval-augmented generation, Python, FastAPI. Data engineering: Kafka, PySpark, Delta Lake, Databricks. How I work: test automation, wrong-source retrieval, duplicate events, teaching Python.](assets/stack.svg)

![](assets/divider.svg)

## GitHub activity

![GitHub activity dashboard: commits, repositories, pull requests, stars and years on GitHub, a commits-per-month line chart, a language breakdown, and a heatmap of commit activity over the last 12 months. Private repositories are counted as numbers only.](assets/stats.svg)

<sub>Refreshed daily by a GitHub Action. Counts include private repositories as numbers only; no private names, code or messages appear anywhere.</sub>

![](assets/divider.svg)

## The code behind the skyline

The animation is a small model of an idempotent consumer, and every light in it is derived from this logic rather than scripted by hand. The stream is deliberately short and fictional, and `evt-1042` is delivered twice, the way an at-least-once queue redelivers after a timeout:

```python
EVENT_STREAM: tuple[Event, ...] = (
    Event("evt-1041", 1.7, "harbourfront"),
    Event("evt-1042", 2.4, "financial-district"),
    Event("evt-1043", 3.1, "entertainment-district"),
    Event("evt-1042", 4.2, "financial-district"),  # redelivery
)
```

The first arrival of an ID is accepted. A repeat is recorded as a duplicate and never applied:

```python
def handle_events(events: Iterable[Event]) -> StreamOutcome:
    """Accept the first arrival of each event ID; set aside every repeat."""
    seen_ids: set[str] = set()
    accepted: list[Event] = []
    duplicates: list[Event] = []
    for event in sorted(events, key=lambda e: e.arrives_at):
        if event.event_id in seen_ids:
            duplicates.append(event)  # already applied: do not apply again
            continue
        seen_ids.add(event.event_id)
        accepted.append(event)
    return StreamOutcome(tuple(accepted), tuple(duplicates))


def lit_windows_at(
    accepted: tuple[Event, ...], seconds: float
) -> frozenset[str]:
    """Windows lit at a moment in time, derived only from accepted events."""
    return frozenset(e.destination for e in accepted if e.arrives_at <= seconds)
```

| What you see | What the code did |
| :-- | :-- |
| A teal signal reaches a window and it lights | First delivery of that ID: accepted, state changed |
| An amber-outlined signal returns to a lit window | Same ID again: recorded as a duplicate, state unchanged |

One test pins that behaviour down: redelivering every event leaves the set of lit windows identical.

```bash
python3 -m pip install pillow
python3 scripts/render_skyline.py                # regenerates assets/toronto-stream.gif
python3 scripts/build_profile.py                 # regenerates the animated sections from live GitHub data
python3 -m unittest discover -s tests            # replay test + checks on every SVG and README link
```
