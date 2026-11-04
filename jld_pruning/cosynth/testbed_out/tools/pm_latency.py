#!/usr/bin/env python3
"""Hold CPU wake latency low for <seconds>: writes 0 to /dev/cpu_dma_latency (PM QoS, caps C-state
exit latency -> cores stay in C0/C1, no deep-C6 wakeup penalty) and sets the performance governor.
Reversible: the C-state cap lifts when this process exits; the governor is restored on exit. Root."""
import os, sys, time, glob, struct
secs = int(sys.argv[1]) if len(sys.argv) > 1 else 120
govs = glob.glob('/sys/devices/system/cpu/cpu*/cpufreq/scaling_governor')
saved = {}
for g in govs:
    try: saved[g] = open(g).read().strip(); open(g, 'w').write('performance')
    except Exception: pass
fd = os.open('/dev/cpu_dma_latency', os.O_WRONLY)
# 10-26 (BIG3 plan 7.1 / 8): 1 us, not 0.  0 us makes every idle logical CPU busy-POLL; on the hyper-threaded hosts
# (ES1 i7-7700, ES2 i7-11700) the polling sibling of a job core took its execution units: a fixed loop on ES2 core 3 ran
# 0.74 s without the cap, 1.05 s with 0 us, 0.81 s with 1 us (the sibling halts in C1, exit latency 1 us; C2 / C3 with
# 253 / 1048 us stay forbidden).  Optional 2nd argument = tolerated latency in us.
lat = int(sys.argv[2]) if len(sys.argv) > 2 else 1
os.write(fd, struct.pack('i', lat))
try:
    time.sleep(secs)
finally:
    os.close(fd)
    for g, v in saved.items():
        try: open(g, 'w').write(v)
        except Exception: pass
