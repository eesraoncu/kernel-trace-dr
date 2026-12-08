#!/bin/bash
# Starts the QNX SDP 8.0 Quick Start image in QEMU without sudo:
#  - KVM acceleration, 8 vCPU, RAM from $QNX_RAM (default 8G)
#  - user-mode network; QNX ssh is forwarded to localhost:2222
#  - serial console on a unix socket (~/ktd-qemu/serial.sock) and logged to ~/ktd-qemu/serial.log
#  - graphics window (QNX desktop) unless HEADLESS=1
IMG=${QNX_IMAGE_DIR:-$HOME/qnx800/images/qemu/qemu/output}
RUN=${KTD_VM_DIR:-$HOME/ktd-qemu}
mkdir -p "$RUN"
RAM=${QNX_RAM:-8G}
cd "$IMG" || exit 1
if [ -f "$RUN/qemu.pid" ] && kill -0 "$(cat "$RUN/qemu.pid")" 2>/dev/null; then
  echo "QEMU already running (pid $(cat "$RUN/qemu.pid"))"; exit 0
fi
rm -f "$RUN/serial.sock"
if [ "${HEADLESS:-0}" = 1 ]; then
  display=(-display none -vga std)
else
  display=(-vga none -device virtio-vga-gl -display sdl,gl=on)
fi
exec qemu-system-x86_64 \
  -name qnx800 -enable-kvm -cpu host -smp 8 -m "$RAM" \
  -drive file=disk-qemu.vmdk,if=ide,id=drv0 \
  -kernel ifs.bin \
  -netdev user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22 \
  -device virtio-net-pci,netdev=net0,mac=52:54:00:cf:bf:ed \
  -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 \
  -chardev socket,id=ser0,path="$RUN/serial.sock",server=on,wait=off,logfile="$RUN/serial.log" \
  -serial chardev:ser0 \
  -pidfile "$RUN/qemu.pid" \
  "${display[@]}"
