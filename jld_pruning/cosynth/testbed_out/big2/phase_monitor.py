"""phase_monitor.py [seconds]: probe the ES3->ES1 class-7 gate phase (tb.probe(): 3 sweeps x 4 phases, ~25 s each)
again and again on the idle testbed and log one line per probe -> runs/phase_monitor.log.  Shows whether the
switches' gate phase stays, drifts or jumps between runs (10-21 evening: run 17 held frames 1-3 ms in the switches
although the pre-run probe had passed 30 s earlier).  Never run it during a run: the probe restarts tcpdump on ES1."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tb

dur = int(sys.argv[1]) if len(sys.argv) > 1 else 600
t0 = time.time()
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs", "phase_monitor.log"), "a") as f:
    f.write(f"=== monitor started {time.strftime('%Y-%m-%d %H:%M:%S')} for {dur} s (us, arrival - send, phases 1.32/26.32/51.32/76.32 x 3)\n")
    while time.time() - t0 < dur:
        d = tb.probe()
        line = time.strftime("%H:%M:%S") + "  " + ("no arrivals" if d is None else " ".join(f"{x:5.0f}" for x in d))
        print(line, flush=True)
        f.write(line + "\n"); f.flush()
