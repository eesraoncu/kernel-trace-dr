#!/bin/bash
# One-time ssh setup for the QNX QEMU target started with run_qnx.sh.
# Logs in on the serial console as root/root, installs your public key and allows key-only
# root login (the Quick Start image ships with PermitRootLogin no). The VM is reachable only
# from this machine (127.0.0.1:2222). Writes ~/ktd-qemu/ssh_config with the host alias "qnx".
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
RUN=${KTD_VM_DIR:-$HOME/ktd-qemu}
KEY=${KTD_SSH_KEY:-$HOME/.ssh/id_ed25519}
[ -f "$KEY.pub" ] || ssh-keygen -t ed25519 -N "" -f "$KEY"
PUB=$(cat "$KEY.pub")
python3 "$HERE/qnx_serial.py" login >/dev/null
python3 "$HERE/qnx_serial.py" run "mkdir -p \$HOME/.ssh && grep -qF '$PUB' \$HOME/.ssh/authorized_keys 2>/dev/null || echo '$PUB' >> \$HOME/.ssh/authorized_keys; chmod 700 \$HOME/.ssh; chmod 600 \$HOME/.ssh/authorized_keys; echo 'PermitRootLogin prohibit-password' > /etc/ssh/sshd_config.d/00-ktd-root-key.conf; slay -s SIGHUP sshd; mkdir -p /data/ktd"
cat > "$RUN/ssh_config" <<CFG
Host qnx
  HostName 127.0.0.1
  Port 2222
  User root
  IdentityFile $KEY
  StrictHostKeyChecking no
  UserKnownHostsFile $RUN/known_hosts
  LogLevel ERROR
CFG
sleep 1
ssh -F "$RUN/ssh_config" -o BatchMode=yes qnx 'uname -a' && echo "ssh ok: ssh -F $RUN/ssh_config qnx"
