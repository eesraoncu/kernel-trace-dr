#!/bin/sh
# Run on the QNX target as root. Captures one kernel trace for one Bug Zoo binary.
#   ./run_scenario.sh priority_inversion_bug
# Output: /tmp/<binary>.kev and /tmp/<binary>.txt (traceprinter text)

BIN="$1"
if [ -z "$BIN" ]; then
    echo "usage: $0 <bug_zoo_binary>" >&2
    exit 1
fi

KEV="/tmp/${BIN}.kev"
TXT="/tmp/${BIN}.txt"
rm -f "$KEV" "$TXT"

# Daemon mode (-d1): tracelogger waits until the program starts tracing itself.
# -w = wide events (more parameters per event), -n 0 = keep logging until stopped.
tracelogger -d1 -w -n 0 -f "$KEV" &
TL_PID=$!
sleep 1

"./$BIN"

sleep 1
kill "$TL_PID" 2>/dev/null
wait "$TL_PID" 2>/dev/null

traceprinter -f "$KEV" > "$TXT"
echo "trace: $KEV"
echo "text : $TXT ($(wc -l < "$TXT") lines)"
