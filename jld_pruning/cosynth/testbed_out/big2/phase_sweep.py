"""root: send one UDP probe per 100 ms cycle at a sweep of phases (skb priority PRIO), 100 ms apart, and print the
send phase of each; the receiving host captures the arrivals in the same order.
usage: python3 phase_sweep.py <prio> <dst_ip> <dst_port> <phase_ms_start> <phase_ms_end> <step_ms>"""
import socket, sys, time

prio, dst, port = int(sys.argv[1]), sys.argv[2], int(sys.argv[3])
p0, p1, step = float(sys.argv[4]), float(sys.argv[5]), float(sys.argv[6])
phases = []
p = p0
while p <= p1 + 1e-9:
    phases.append(round(p, 3))
    p += step
H = 0.1
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_PRIORITY, prio)
t = (int(time.time() / H) + 3) * H
for i, ph in enumerate(phases):
    target = t + i * H + ph / 1e3
    while time.time() < target - 0.002:
        time.sleep(0.0005)
    while time.time() < target:
        pass
    s.sendto(b"sweep%03d" % i + bytes(100), (dst, port))
    actual = (time.time() % H) * 1e6
    print(f"probe {i:2d} sent at phase {ph:6.3f} ms (actual {actual:7.0f} us)")
