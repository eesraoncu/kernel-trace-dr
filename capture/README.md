# capture

Runs a program on the QNX target under `tracelogger` and brings the `.kev` back to the host,
plus its `traceprinter` text when the host SDP is on `PATH`.

```bash
source ~/qnx800/qnxsdp-env.sh                 # host traceprinter for the .txt
python -m capture status                      # uname, kernel (procnto-smp-instr), tracelogger
python -m capture priority_inversion_bug      # Bug Zoo binary, uploaded from bug_zoo/build/x86_64
python -m capture my_app --binary ./my_app --mode duration --seconds 2 -- --arg 1
```

| Mode | tracelogger | Use for |
| --- | --- | --- |
| `self` (default) | `tracelogger -d1 -w -n 0 -f <kev>` | programs that start/stop tracing themselves with `TraceEvent()` (Bug Zoo) |
| `duration` | `tracelogger -w -n 0 -s <seconds> -f <kev>` | any program: the whole system is traced while it runs |

Traces are saved as `traces/<program>_<YYYY-MM-DD>.kev`. An existing file is never
overwritten: a time suffix is added. `KTD_TRACE_DIR` changes the folder.

Target settings: `KTD_SSH_HOST` (default `qnx`), `KTD_SSH_CONFIG` (default
`~/ktd-qemu/ssh_config`), `KTD_REMOTE_DIR` (default `/data/ktd`).

## QNX target in QEMU (Ubuntu 22.04 / 24.04 host)

1. Install QEMU: `sudo apt install qemu-system-x86 qemu-utils`.
2. In QNX Software Center install *QNX SDP 8.0* to `~/qnx800`, then
   *QNX SDP 8.0 Quick Start Target Image for QEMU*. Unpack it:
   `cd ~/qnx800/images/qemu && ./unpack_qemu_image.sh`.
   Optional, frees ~43 GB: `fallocate --dig-holes ~/qnx800/images/qemu/qemu/output/disk-qemu`.
3. Start it: `capture/qemu/run_qnx.sh`. No sudo: KVM, 8 vCPU, 8 GB (`QNX_RAM`), user-mode
   network with QNX ssh on `127.0.0.1:2222`, QNX desktop in a window (`HEADLESS=1` hides it),
   serial console on `~/ktd-qemu/serial.sock` (log: `serial.log`).
4. Once, after the first boot: `capture/qemu/setup_ssh.sh`. It logs in on the serial console
   (root/root), installs your ssh key, allows **key-only** root login (the image ships with
   `PermitRootLogin no`) and writes `~/ktd-qemu/ssh_config` (host alias `qnx`).
5. Check: `./ktd status`.

The Quick Start image has `tracelogger` and the instrumented kernel `procnto-smp-instr`,
but no `traceprinter`; the `.txt` is made on the host.

`capture/qemu/qnx_serial.py run '<cmd>'` runs a command on the serial console when ssh is not
set up yet.
