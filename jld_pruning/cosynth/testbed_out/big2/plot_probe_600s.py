"""plot_probe_600s.py  (local, 10-23): figures for the probe-only gate experiments.
  probe_600s_10ms.png / probe_600s_5ms.png : latency of the four launch-time probe streams over the 600-s window,
      one panel per stream, with the predicted 256.1-s switch events as dashed lines.
  probe_design_10ms.png / probe_design_5ms.png : one gate cycle as installed (gate open intervals per class) with the
      four probe launch phases, and the same cycle after the measured shift, showing which probes get held.
Input: scratchpad/cm_test/ct4_M101.pcap (10 ms), ct4_M51.pcap (5 ms) — hardware RX timestamps at ES1, payload = seq + launch time."""
import calendar, datetime, os, struct, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

SCR = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Temp", "claude",
                   "c--Users-Kefan-OneDrive---The-Pennsylvania-State-University-Documents-GitHub-Computing-Network-Coscheduling",
                   "09a16899-1aef-4cab-b551-767780758055", "scratchpad", "cm_test")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs", "probe_figs")
os.makedirs(OUT, exist_ok=True)
E0 = calendar.timegm((2026, 10, 23, 16, 27, 47)) + 0.8        # a measured event instant (UTC); period 256.07 s
PERIOD = 256.07
COL = {"c7-start": "#2a78d6", "c7-end": "#eb6834", "c6-start": "#1baf7a", "c6-end": "#eda100"}
PORT = {7996: "c7-start", 7999: "c7-end", 7995: "c6-start", 7998: "c6-end"}


def frames(path):
    with open(path, "rb") as f:
        gh = f.read(24); magic = struct.unpack("<I", gh[:4])[0]; nsdiv = 1e9 if magic == 0xa1b23c4d else 1e6
        while True:
            ph = f.read(16)
            if len(ph) < 16:
                return
            sec, frac, incl, orig = struct.unpack("<IIII", ph); d = f.read(incl)
            if len(d) < incl:
                return
            yield sec + frac / nsdiv, d


def load(path):
    series = {k: ([], []) for k in PORT.values()}
    for t, d in frames(path):
        off = 18 if struct.unpack("!H", d[12:14])[0] == 0x8100 else 14
        if d[off + 9] != 17:
            continue
        u = off + (d[off] & 0xf) * 4; p = struct.unpack("!H", d[u + 2:u + 4])[0]; pl = d[u + 8:]
        if p not in PORT or len(pl) < 12:
            continue
        seq, tx = struct.unpack("!IQ", pl[:12]); lat = (t * 1e9 - tx) / 1000.0
        if lat > 50000 or lat < 0:
            continue
        series[PORT[p]][0].append(t); series[PORT[p]][1].append(lat / 1000.0)
    return series


def ts(t):
    return datetime.datetime.utcfromtimestamp(t).strftime("%H:%M:%S")


def latency_figure(pcap, cycle_ms, out):
    series = load(os.path.join(SCR, pcap))
    t0 = min(v[0][0] for v in series.values() if v[0]); t1 = max(v[0][-1] for v in series.values() if v[0])
    k0 = int((t0 - E0) // PERIOD) + 1
    events = [E0 + k * PERIOD for k in range(k0, k0 + 5) if E0 + k * PERIOD < t1]
    half = cycle_ms / 2
    phases = {"c7-start": 0.1, "c7-end": half - 0.1, "c6-start": half + 0.1, "c6-end": cycle_ms - 0.1}
    fig, axes = plt.subplots(4, 1, figsize=(13, 9), sharex=True)
    for ax, name in zip(axes, ("c7-start", "c7-end", "c6-start", "c6-end")):
        t, lat = series[name]
        ax.plot([x - t0 for x in t], lat, ".", ms=2.5, color=COL[name], rasterized=True)
        for e in events:
            ax.axvline(e - t0, color="#555555", lw=1, ls="--")
        ax.set_ylabel("delay (ms)")
        ax.set_ylim(-0.1, {10: 4.2, 5: 2.2, 1: 0.6}.get(cycle_ms, 2.2))
        ax.grid(alpha=0.25)
        cls = "class 7" if name.startswith("c7") else "class 6"
        ax.text(0.01, 0.86, f"{name}: {cls} probe launched at {phases[name]:.1f} ms of every {cycle_ms:.0f}-ms cycle",
                transform=ax.transAxes, fontsize=10, color="#222222")
    axes[-1].set_xlabel(f"seconds since the first probe ({ts(t0)} UTC)")
    axes[0].set_title(f"Probe-only gate watch, {cycle_ms:.0f}-ms gate cycle, no other traffic: delay ES3 -> ES1 of the four probe streams\n"
                      f"(16 us = gate open; larger = held until the next opening).  Dashed lines = predicted 256-s switch events: "
                      + ", ".join(ts(e) for e in events) + " UTC", fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    print("wrote", out, "events", [ts(e) for e in events])


def design_figure(cycle_ms, shift_ms, out):
    half = cycle_ms / 2
    phases = {"c7-start": 0.1, "c7-end": half - 0.1, "c6-start": half + 0.1, "c6-end": cycle_ms - 0.1}
    fig, axes = plt.subplots(2, 1, figsize=(13, 6.5), sharex=True)
    for ax, s, title in ((axes[0], 0.0, f"as installed: class 7 open [0, {half:g}) ms, class 6 open [{half:g}, {cycle_ms:g}) ms"),
                         (axes[1], shift_ms, f"after the measured shift ({shift_ms:+.2f} ms): the same table moved by one constant")):
        for row, (cls, a, b, col) in enumerate(((7, 0, half, "#2a78d6"), (6, half, cycle_ms, "#1baf7a"))):
            y = 1 - row
            for k in (-1, 0, 1):
                ax.add_patch(Rectangle((a + s + k * cycle_ms, y - 0.3), b - a, 0.6, fc=col, alpha=0.35, ec="none"))
            ax.text(-0.02 * cycle_ms, y, f"class {cls} gate", ha="right", va="center", fontsize=10)
        for name, ph in phases.items():
            y = 1 if name.startswith("c7") else 0
            cls_open = ((0 + s) % cycle_ms <= ph < (half + s) % cycle_ms) if name.startswith("c7") else True
            a, b = ((0, half) if name.startswith("c7") else (half, cycle_ms))
            inside = ((ph - s) % cycle_ms) >= a and ((ph - s) % cycle_ms) < b
            ax.annotate("", xy=(ph, y + 0.32), xytext=(ph, y + 0.95), arrowprops=dict(arrowstyle="->", color=COL[name], lw=2))
            ax.text(ph, y + 0.98, f"{name}\n{ph:g} ms\n{'passes' if inside else 'HELD'}", ha="center", va="bottom", fontsize=9,
                    color="#222222" if inside else "#b00000")
        ax.set_xlim(-0.05 * cycle_ms, cycle_ms * 1.05); ax.set_ylim(-0.6, 2.6); ax.set_yticks([])
        ax.set_title(title, fontsize=10, loc="left")
        ax.grid(axis="x", alpha=0.25)
    axes[-1].set_xlabel(f"ms within one {cycle_ms:g}-ms gate cycle (TAI grid; the same on all 8 switch ports)")
    fig.suptitle(f"Probe design, {cycle_ms:g}-ms cycle: shaded = gate open; arrows = launch instants of the four probe streams "
                 "(one 300-B frame per stream per cycle, NIC launch time, VLAN PCP 7 / 6)", fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    print("wrote", out)


latency_figure("ct4_M101.pcap", 10, os.path.join(OUT, "probe_600s_10ms.png"))
latency_figure("ct4_M51.pcap", 5, os.path.join(OUT, "probe_600s_5ms.png"))
design_figure(10, -1.21, os.path.join(OUT, "probe_design_10ms.png"))
design_figure(5, +1.25, os.path.join(OUT, "probe_design_5ms.png"))

latency_figure("ct4_M11.pcap", 1, os.path.join(OUT, "probe_600s_1ms.png"))
design_figure(1, 0.0, os.path.join(OUT, "probe_design_1ms.png"))
