# interfaces/cli: `ktd`

One command for the whole flow. Python 3.10+, no dependencies; run `./ktd` from the repo
root or put the folder on `PATH`.

```bash
source ~/qnx800/qnxsdp-env.sh    # host traceprinter, needed for .kev files

./ktd status                                   # is the QNX target reachable?
./ktd capture priority_inversion_bug           # trace a program on the target
./ktd analyze priority_inversion_bug_2026-12-08
./ktd explain priority_inversion_bug_2026-12-08 --ask "Why does my control loop jitter?"
./ktd doctor  priority_inversion_bug --ask "Why does my control loop jitter?"   # capture + analyze + explain
./ktd compare priority_inversion_bug_2026-12-08 priority_inversion_fixed_2026-12-08
./ktd compare priority_inversion_bug priority_inversion_fixed --capture         # capture both first
./ktd traces
```

A trace can be given as a path or as a name from `traces/` (without extension). Without
`traceprinter` on `PATH`, the saved `.txt` is used.

`--json` (before the command, e.g. `./ktd --json analyze x`) prints JSON. `explain` and
`doctor` take `--lang en|tr`, `--no-llm`, `--model`, `--finding F1`. `capture`, `doctor` and
`compare --capture` take `--mode self|duration` and `--seconds`.

All commands go through `interfaces/service.py`, which the web UI and the MCP server use too.
