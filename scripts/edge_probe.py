"""Outside-the-house reachability probe for the Sirens Eco server (COI-5441).

Run by .github/workflows/edge-probe.yml on a GitHub-hosted runner. It prints no addresses,
because run logs on this repo are public. The UDP bursts carry no Eco protocol, so the
server drops them, and kserv's UDP receive counters are what show whether they arrived.
"""

import socket
import subprocess
import sys
import time
import urllib.request

HOST = "eco.coilysiren.me"
BURSTS = int(sys.argv[1]) if len(sys.argv) > 1 else 3
RATE, COUNT = 300, 3000


def now(t=None):
    return time.strftime("%H:%M:%SZ", time.gmtime(t))


def dig(resolver):
    out = subprocess.run(
        ["dig", "+short", HOST, "A", f"@{resolver}"], capture_output=True, text=True, timeout=15
    ).stdout.split()
    return out[-1] if out else ""


a, b = dig("1.1.1.1"), dig("8.8.8.8")
print(
    "DNS:",
    "resolves via 1.1.1.1" if a else "NO answer via 1.1.1.1",
    "/",
    "1.1.1.1 and 8.8.8.8 agree" if a == b else "resolvers DISAGREE",
    flush=True,
)

for i in range(1, 6):
    t0 = time.time()
    try:
        with urllib.request.urlopen(f"http://{HOST}:3001/info", timeout=10) as r:
            r.read()
            result = f"HTTP {r.status} in {time.time() - t0:.2f}s"
    except Exception as e:
        result = f"FAILED after {time.time() - t0:.2f}s: {type(e).__name__}"
    print(f"{now()} TCP 3001 try {i}: {result}", flush=True)
    time.sleep(2)

addr = (socket.gethostbyname(HOST), 3000)
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
for burst in range(1, BURSTS + 1):
    t0 = time.time()
    print(f"UDP 3000 burst {burst} start {now(t0)}", flush=True)
    for i in range(COUNT):
        sock.sendto(b"COI-5441 edge probe", addr)
        delay = t0 + (i + 1) / RATE - time.time()
        if delay > 0:
            time.sleep(delay)
    print(f"UDP 3000 burst {burst} end {now()}", flush=True)
    time.sleep(20)
