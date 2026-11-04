#!/usr/bin/env python3
"""probe_train.py <dst_ip> <dst_port> <n_datagrams> <datagram_bytes> <bursts> <gap_s> [pace_us]
Send `bursts` bursts of `n_datagrams` UDP datagrams of `datagram_bytes` each to dst_ip:dst_port (the same shape as a
fragmented DDS sample: one 65-KB datagram per RTPS fragment), `gap_s` seconds apart.  Optional pace_us = sleep between
the datagrams of a burst (0 = back to back, the DDS behaviour).  Prints the wall time per burst.
Run on the SENDER host (not in the container): the netfilter MARK / tc fw rules of the deployment classify by dst port.
"""
import socket, sys, time
ip, port, n, size, bursts, gap = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), float(sys.argv[6])
pace = int(sys.argv[7]) / 1e6 if len(sys.argv) > 7 else 0.0
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 64 << 20)
payload = bytes(size)
for b in range(bursts):
    t0 = time.perf_counter()
    for i in range(n):
        s.sendto(payload, (ip, port))
        if pace:
            time.sleep(pace)
    print(f"burst {b}: {n} x {size} B = {n * size / 1e6:.2f} MB handed to the stack in {(time.perf_counter() - t0) * 1e3:.1f} ms", flush=True)
    time.sleep(gap)
