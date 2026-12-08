# interfaces/web

Timeline of the trace with the problem highlighted, findings, explanations and a question
box answered by the local model. Standard library only, no build step.

```bash
source ~/qnx800/qnxsdp-env.sh       # host traceprinter for .kev files
python -m interfaces.web            # http://127.0.0.1:8765
```

`http://127.0.0.1:8765/#compare` opens the before/after tab and runs the comparison.

![Analyze](../../docs/img/web_analyze.png)

- **Timeline**: one lane per thread of the program, ordered by priority. Colour = thread
  state: running, blocked on a lock (SEM/MUTEX), ready but waiting for the CPU, blocked on IPC
  (SEND/REPLY/RECEIVE); sleeping recedes as a thin grey line. Each finding's time range is
  shaded and labelled. Scroll to zoom, drag to pan, double-click to reset; hover a segment for
  its state and times. *Table view* gives the time per state in the visible window.
- **Findings**: detector evidence, fix and event numbers. *Explain* asks the local model;
  every claim lists the events it cites.
- **Event chips**: click `#7648` to draw that event on the timeline (shift-click: all events
  of the claim); hover the line for the raw event (`KTD|lock_wait|res=A|...`). Every
  statement can be checked against the trace.
- **Capture on QNX**: runs a program on the target under `tracelogger` and opens the new trace.
- **Before / after**: verdict, measurements and both timelines on the same time scale.

![Before / after](../../docs/img/web_compare.png)

API (JSON), used by the page:

| Method | Path | Body / query |
| --- | --- | --- |
| GET | `/api/traces`, `/api/status` | |
| GET | `/api/analyze`, `/api/timeline` | `?trace=<name>` |
| GET | `/api/events` | `?trace=<name>&ids=7648,8356` |
| POST | `/api/explain` | `{"trace", "finding", "lang"}` |
| POST | `/api/ask` | `{"trace", "question"}` |
| POST | `/api/compare` | `{"before", "after"}` |
| POST | `/api/capture` | `{"program", "mode", "seconds"}` |

Security: it listens on 127.0.0.1 only (it can run programs on the QNX target). Traces are
addressed by their name in `traces/`, never by a path; program names allow only letters,
digits, `_`, `-`, `.`.

Colours: thread states use categorical slots 1-4 in fixed order, validated for colour-vision
deficiency in light and dark mode; severity uses the status colours with an icon and a label.
Light-mode contrast of three state colours is below 3:1, so the legend, tooltips and the
table view carry the same information.
