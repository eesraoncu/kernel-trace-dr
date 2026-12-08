"""Builds synthetic traceprinter text for the three Bug Zoo scenarios.

These are stand-ins until real traces arrive from the QNX target. They follow the classic
traceprinter layout (t:<cycles> CPU:<n> CLASS :EVENT key:value ...) at 1 GHz, and replay
the single-CPU schedule each Bug Zoo program produces.

Run directly to (re)write tests/fixtures/*.txt:
    python -m tests.synth
"""

from __future__ import annotations

from pathlib import Path

MS = 1_000_000
US = 1_000
PID = 4100


class TraceBuilder:
    def __init__(self, name: str):
        self.name = name
        self.lines: list[tuple[int, int, str]] = []
        self.seq = 0
        self.running: int | None = None
        self.prio: dict[int, int] = {}

    def _add(self, t: int, text: str) -> None:
        self.lines.append((t, self.seq, text))
        self.seq += 1

    def process(self, t: int, name: str) -> None:
        self._add(
            t,
            f"t:0x{t & 0xFFFFFFFF:08x} CPU:00 PROCESS :PROCCREATE_NAME\n"
            f"                      ppid:1\n"
            f"                       pid:{PID}\n"
            f"                      name:{name}",
        )

    def thread(self, t: int, tid: int, name: str, prio: int) -> None:
        self.prio[tid] = prio
        self._add(t, f"t:0x{t & 0xFFFFFFFF:08x} CPU:00 THREAD  :THCREATE      pid:{PID} tid:{tid}")
        self.mark(t, tid, f"thread|name={name}|prio={prio}")

    def state(self, t: int, tid: int, state: str) -> None:
        self._add(
            t,
            f"t:0x{t & 0xFFFFFFFF:08x} CPU:00 THREAD  :TH{state:<10} pid:{PID} tid:{tid} "
            f"priority:{self.prio.get(tid, 10)} policy:1",
        )

    def run(self, t: int, tid: int, previous_state: str = "READY") -> None:
        """tid gets the CPU; the thread that had it moves to previous_state."""
        if self.running is not None and self.running != tid:
            self.state(t, self.running, previous_state)
        self.state(t, tid, "RUNNING")
        self.running = tid

    def block(self, t: int, tid: int, state: str) -> None:
        self.state(t, tid, state)
        if self.running == tid:
            self.running = None

    def mark(self, t: int, tid: int, body: str) -> None:
        self._add(
            t,
            f't:0x{t & 0xFFFFFFFF:08x} CPU:00 USREVENT:EVENT:100, str:"KTD|{body}|pid={PID}|tid={tid}"',
        )

    def text(self) -> str:
        head = [
            "TRACEPRINTER version 1.02",
            " -- HEADER FILE INFORMATION -- ",
            f"       TRACE_FILE_NAME:: {self.name}.kev",
            "  TRACE_CYCLES_PER_SEC:: 1000000000",
            "         TRACE_CPU_NUM:: 1",
            "         TRACE_SYSNAME:: QNX",
            " -- KERNEL EVENTS -- ",
            "t:0x00000000 CPU:00 CONTROL :TIME msb:0x00000000 lsb(offset):0x00000000",
        ]
        body = [text for _, _, text in sorted(self.lines)]
        return "\n".join(head + body) + "\n"


# ---------------------------------------------------------------- priority inversion

def priority_inversion(fixed: bool) -> str:
    b = TraceBuilder(f"priority_inversion_{'fixed' if fixed else 'bug'}")
    low, mid, high = 2, 3, 4
    b.process(0, "priority_inversion")
    b.mark(0, 1, f"scenario|name=priority_inversion|variant={'fixed' if fixed else 'bug'}")
    for tid, name, prio in ((low, "low_logger", 10), (mid, "mid_compute", 20), (high, "high_control", 30)):
        b.thread(1 * US, tid, name, prio)
        b.state(1 * US, tid, "NANOSLEEP")

    for i in range(5):
        t0 = 10 * MS + i * 50 * MS
        b.run(t0, low)
        b.mark(t0 + 10 * US, low, "lock_wait|res=A")
        b.mark(t0 + 20 * US, low, "lock_acquired|res=A")

        b.run(t0 + 1 * MS, high)  # low -> READY
        b.mark(t0 + 1 * MS + 10 * US, high, "lock_wait|res=A")
        lock_state = "MUTEX" if fixed else "SEM"
        b.block(t0 + 1 * MS + 20 * US, high, lock_state)

        if fixed:
            # low inherits prio 30: mid becomes READY but cannot preempt it.
            b.run(t0 + 1 * MS + 20 * US, low)
            b.state(t0 + 2 * MS, mid, "READY")
            release = t0 + 5 * MS + 20 * US
            b.mark(release, low, "lock_released|res=A")
            b.run(release + 5 * US, high)  # low -> READY (back to prio 10)
            b.mark(release + 10 * US, high, "lock_acquired|res=A")
            b.mark(release + 210 * US, high, "lock_released|res=A")
            b.block(release + 220 * US, high, "NANOSLEEP")
            b.run(release + 225 * US, mid)
            b.mark(release + 230 * US, mid, "work_begin")
            b.mark(release + 30 * MS + 230 * US, mid, "work_end")
            b.block(release + 30 * MS + 240 * US, mid, "NANOSLEEP")
            b.run(release + 30 * MS + 245 * US, low)
            b.block(release + 30 * MS + 300 * US, low, "NANOSLEEP")
        else:
            b.run(t0 + 1 * MS + 20 * US, low)
            b.run(t0 + 2 * MS, mid)  # mid preempts the holder
            b.mark(t0 + 2 * MS + 10 * US, mid, "work_begin")
            b.mark(t0 + 32 * MS, mid, "work_end")
            b.block(t0 + 32 * MS + 10 * US, mid, "NANOSLEEP")
            b.run(t0 + 32 * MS + 15 * US, low)
            release = t0 + 36 * MS
            b.mark(release, low, "lock_released|res=A")
            b.run(release + 5 * US, high)
            b.mark(release + 10 * US, high, "lock_acquired|res=A")
            b.mark(release + 210 * US, high, "lock_released|res=A")
            b.block(release + 220 * US, high, "NANOSLEEP")
            b.run(release + 225 * US, low)
            b.block(release + 280 * US, low, "NANOSLEEP")
    return b.text()


# ---------------------------------------------------------------- deadline miss

def deadline_miss(fixed: bool) -> str:
    """Single-CPU fixed-priority schedule simulated in 10 us ticks."""
    b = TraceBuilder(f"deadline_miss_{'fixed' if fixed else 'bug'}")
    ctrl, logger = 2, 3
    b.process(0, "deadline_miss")
    b.mark(0, 1, f"scenario|name=deadline_miss|variant={'fixed' if fixed else 'bug'}")
    b.thread(1 * US, ctrl, "control_loop", 20)
    b.thread(1 * US, logger, "telemetry_logger", 10 if fixed else 25)
    b.mark(2 * US, ctrl, "period|name=control_loop|period_us=5000|deadline_us=5000")
    b.state(3 * US, ctrl, "NANOSLEEP")
    b.state(3 * US, logger, "NANOSLEEP")

    tick = 10 * US
    start = 10 * MS
    tasks = {
        ctrl: {"prio": 20, "releases": [start + k * 5 * MS for k in range(60)], "work": 1 * MS,
               "begin": "cycle_start|name=control_loop|seq={n}", "end": "cycle_end|name=control_loop|seq={n}"},
        logger: {"prio": 10 if fixed else 25, "releases": [start + 2 * MS + k * 50 * MS for k in range(6)],
                 "work": 8 * MS, "begin": "work_begin", "end": "work_end"},
    }
    jobs = {tid: {"n": 0, "left": 0, "started": False} for tid in tasks}
    state = {ctrl: "NANOSLEEP", logger: "NANOSLEEP"}
    running = None
    t = start
    horizon = start + 320 * MS
    while t < horizon:
        for tid, task in tasks.items():
            job = jobs[tid]
            if job["left"] == 0 and job["n"] < len(task["releases"]) and task["releases"][job["n"]] <= t:
                job["left"], job["started"] = task["work"], False
                if state[tid] != "READY":
                    b.state(t, tid, "READY")
                    state[tid] = "READY"
        ready = [tid for tid in tasks if jobs[tid]["left"] > 0]
        pick = max(ready, key=lambda x: tasks[x]["prio"]) if ready else None
        if pick != running:
            if running is not None and jobs[running]["left"] > 0:
                b.state(t, running, "READY")
                state[running] = "READY"
            if pick is not None:
                b.state(t, pick, "RUNNING")
                state[pick] = "RUNNING"
            running = pick
        if pick is not None:
            job = jobs[pick]
            if not job["started"]:
                b.mark(t, pick, tasks[pick]["begin"].format(n=job["n"]))
                job["started"] = True
            job["left"] -= tick
            if job["left"] <= 0:
                job["left"] = 0
                b.mark(t + tick, pick, tasks[pick]["end"].format(n=job["n"]))
                job["n"] += 1
                b.state(t + tick, pick, "NANOSLEEP")
                state[pick] = "NANOSLEEP"
                running = None
        t += tick
    return b.text()


# ---------------------------------------------------------------- ipc chain

def ipc_chain(fixed: bool) -> str:
    b = TraceBuilder(f"ipc_chain_{'fixed' if fixed else 'bug'}")
    srv_b, srv_a, client = 2, 3, 4
    b.process(0, "ipc_chain")
    b.mark(0, 1, f"scenario|name=ipc_chain|variant={'fixed' if fixed else 'bug'}")
    b.thread(1 * US, srv_b, "server_b_storage", 15)
    b.thread(1 * US, srv_a, "server_a_config", 15)
    b.thread(1 * US, client, "client_ui", 20)
    b.state(2 * US, srv_b, "RECEIVE")
    b.state(2 * US, srv_a, "RECEIVE")
    b.state(2 * US, client, "NANOSLEEP")

    start = 10 * MS
    for req in range(20):
        t = start + req * 10 * MS
        b.run(t, client)
        b.mark(t + 5 * US, client, f"ipc_begin|req={req}|budget_us=2000")
        b.block(t + 10 * US, client, "SEND")
        b.state(t + 15 * US, client, "REPLY")
        b.run(t + 15 * US, srv_a)
        b.mark(t + 20 * US, srv_a, f"ipc_hop|req={req}|server=A")
        if fixed:
            b.mark(t + 40 * US, srv_a, f"ipc_work_begin|req={req}|server=B")  # pulse queued
            b.block(t + 60 * US, srv_a, "RECEIVE")
            b.run(t + 65 * US, client)
            b.mark(t + 70 * US, client, f"ipc_end|req={req}")
            b.block(t + 80 * US, client, "NANOSLEEP")
            b.run(t + 85 * US, srv_b)
            b.mark(t + 85 * US + 12 * MS - 1 * MS, srv_b, f"ipc_work_end|req={req}|server=B")
            b.block(t + 85 * US + 12 * MS - 1 * MS + 5 * US, srv_b, "RECEIVE")
        else:
            b.block(t + 30 * US, srv_a, "SEND")
            b.state(t + 35 * US, srv_a, "REPLY")
            b.run(t + 35 * US, srv_b)
            b.mark(t + 40 * US, srv_b, f"ipc_hop|req={req}|server=B")
            b.mark(t + 45 * US, srv_b, f"ipc_work_begin|req={req}|server=B")
            b.mark(t + 45 * US + 12 * MS, srv_b, f"ipc_work_end|req={req}|server=B")
            b.block(t + 50 * US + 12 * MS, srv_b, "RECEIVE")
            b.run(t + 55 * US + 12 * MS, srv_a)
            b.block(t + 65 * US + 12 * MS, srv_a, "RECEIVE")
            b.run(t + 70 * US + 12 * MS, client)
            b.mark(t + 75 * US + 12 * MS, client, f"ipc_end|req={req}")
            b.block(t + 85 * US + 12 * MS, client, "NANOSLEEP")
    return b.text()


SCENARIOS = {
    "priority_inversion": priority_inversion,
    "deadline_miss": deadline_miss,
    "ipc_chain": ipc_chain,
}


def write_fixtures(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for name, build in SCENARIOS.items():
        for fixed in (False, True):
            path = folder / f"{name}_{'fixed' if fixed else 'bug'}.txt"
            path.write_text(build(fixed), encoding="utf-8")
            written.append(path)
    return written


if __name__ == "__main__":
    for p in write_fixtures(Path(__file__).parent / "fixtures"):
        print(p)
