#!/usr/bin/env python3
"""Run commands on the QNX VM through its serial console socket.

    qnx_serial.py login            # log in as root/root if a login prompt is showing
    qnx_serial.py run 'uname -a'   # run a command and print its output
"""
import os, re, socket, sys, time

SOCK = os.path.join(os.environ.get("KTD_VM_DIR", os.path.expanduser("~/ktd-qemu")), "serial.sock")


def connect():
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(SOCK)
    s.settimeout(0.3)
    return s


def read_until(s, patterns, timeout=15.0):
    buf, end = "", time.time() + timeout
    while time.time() < end:
        try:
            data = s.recv(65536)
            if data:
                buf += data.decode("utf-8", "replace")
                if any(re.search(p, buf) for p in patterns):
                    return buf
        except socket.timeout:
            pass
    return buf


def send(s, text):
    s.sendall(text.encode())


def login(s, user="root", password="root"):
    send(s, "\r")
    out = read_until(s, [r"login:\s*$", r"[#$] $"], 5)
    if re.search(r"login:\s*$", out):
        send(s, user + "\r")
        out = read_until(s, [r"[Pp]assword:\s*$"], 10)
        send(s, password + "\r")
        out = read_until(s, [r"[#$] $", r"incorrect"], 15)
    return out


def run(s, cmd, timeout=60.0):
    marker = f"__KTD_DONE_{int(time.time()*1000)}__"
    send(s, f"{cmd}; echo {marker}$?\r")
    out = read_until(s, [marker + r"\d+"], timeout)
    out = out.replace("\r", "")
    lines = out.split("\n")
    body = [l for l in lines[1:] if marker not in l]
    m = re.search(marker + r"(\d+)", out)
    print("\n".join(body).rstrip())
    return int(m.group(1)) if m else 124


if __name__ == "__main__":
    s = connect()
    if sys.argv[1] == "login":
        print(login(s).replace("\r", "")[-500:])
    elif sys.argv[1] == "run":
        sys.exit(run(s, sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 60.0))
