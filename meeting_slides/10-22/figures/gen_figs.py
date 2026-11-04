"""Generate the data-driven figures of the 10-22 deck: fig_gantt_big2.tex (one hyperperiod of the compute schedule),
fig_results_big2.tex (measured data ages of run TBBIG2_22 vs bounds), gatemap_flood.png (switch gate map in the synthetic
flood experiments), and copy the two run-22 figures (frame_errors.png, edge_veh_sf_hp.png)."""
import json, os, shutil
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
BIG2 = os.path.join(HERE, "..", "..", "..", "jld_pruning", "cosynth", "testbed_out", "big2")
j = json.load(open(os.path.join(BIG2, "deploy", "big2a", "tb.json"))); T, S = j["tasks"], j["sched_us"]

# ---------------------------------------------------------------- Gantt (TikZ)
rows = [("es1:c6", "ES1 core 6 (harness)"), ("es1:c1", "ES1 core 1 (13 tasks)"), ("es3:c2", "ES3 core 2 (11 tasks)")]
E1 = set(j["chains"][0]["tasks"])
lines = ["% one hyperperiod of the synthesized compute schedule of the BIG2 instance (deploy big2a); x in ms",
         "\\resizebox{\\textwidth}{!}{%", "\\begin{tikzpicture}[font=\\scriptsize, x=0.12cm, y=0.62cm]",
         "\\newcommand{\\job}[5]{\\draw[fill=#5, draw=black!60] (#2,#1-0.3) rectangle (#2+#3,#1+0.3); \\node[anchor=south, inner sep=0.5pt, font=\\tiny] at (#2+#3/2,#1+0.3) {#4};}",
         "\\newcommand{\\jobB}[5]{\\draw[fill=#5, draw=black!60] (#2,#1-0.3) rectangle (#2+#3,#1+0.3); \\node[anchor=north, inner sep=0.5pt, font=\\tiny] at (#2+#3/2,#1-0.3) {#4};}",
         "\\newcommand{\\jobEB}[5]{\\draw[fill=#5, draw=red!70!black, very thick] (#2,#1-0.3) rectangle (#2+#3,#1+0.3); \\node[anchor=north, inner sep=0.5pt, font=\\tiny] at (#2+#3/2,#1-0.3) {#4};}",
         "\\newcommand{\\jobE}[5]{\\draw[fill=#5, draw=red!70!black, very thick] (#2,#1-0.3) rectangle (#2+#3,#1+0.3); \\node[anchor=south, inner sep=0.5pt, font=\\tiny] at (#2+#3/2,#1+0.3) {#4};}"]
for i, (cu, lab) in enumerate(rows):
    y = len(rows) - 1 - i
    lines.append(f"\\node[anchor=east] at (-1,{y}) {{{lab}}}; \\draw[gray!30] (0,{y}) -- (100,{y});")
lines.append("\\foreach \\x in {0,10,...,100} {\\draw[gray!50] (\\x,-0.6) -- (\\x,2.7); \\node[anchor=north] at (\\x,-0.6) {\\x};}")
lines.append("\\node[anchor=north] at (50,-1.2) {time in the hyperperiod (ms), $H = 100$\\,ms};")
for i, (cu, lab) in enumerate(rows):
    y = len(rows) - 1 - i
    n = 0
    for k, v in sorted(S.items(), key=lambda kv: kv[1]):
        if "@" in k:
            continue
        t = k.split(".")[0]
        if T[t]["cu"] != cu:
            continue
        C = T[t]["C"] / 1000
        fill = "blue!15" if t in ("dag", "veh") else ("orange!30" if t in E1 else "green!25")
        cmd = "\\jobE" if t in E1 else "\\job"
        if C < 2 and n % 2 == 1:      # alternate short labels below the box so that neighbours do not collide
            cmd += "B"
        n += 1
        lines.append(f"{cmd}{{{y}}}{{{v / 1000:g}}}{{{C:g}}}{{{t}}}{{{fill}}}")
lines += ["\\node[anchor=north west, align=left, font=\\tiny] at (0,-1.9) {red outline = jobs of the longest chain E1 (harness $\\to$ \\dots $\\to$ gate, 15 tasks, planned data age 82\\,ms); blue = source tasks; box length = WCET $C$.};",
          "\\end{tikzpicture}}"]
open(os.path.join(HERE, "fig_gantt_big2.tex"), "w", newline="\n").write("\n".join(lines) + "\n")

# ---------------------------------------------------------------- chain results (TikZ pgfplots), run TBBIG2_22
chains = ["E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8", "E9", "E10", "E11", "E12"]
med = [82.18, 32.17, 82.17, 32.17, 14.17, 10.16, 17.37, 59.37, 82.17, 2.21, 51.07, 32.17]
mx = [182.19, 32.22, 182.18, 32.22, 73.17, 110.19, 17.45, 59.46, 182.18, 2.41, 51.15, 32.22]
L = [150, 175, 175, 125, 150, 150, 125, 100, 175, 125, 125, 125]
def coords(v): return " ".join(f"({c},{x})" for c, x in zip(chains, v))
res = ["% measured data age per chain, run TBBIG2_22 (1319 hyperperiods, 150 s), vs the bound",
       "\\begin{tikzpicture}", "\\begin{axis}[ybar, bar width=7pt, width=0.96\\textwidth, height=5.6cm, ymin=0, ymax=215, ylabel={ms},",
       "  symbolic x coords={" + ",".join(chains) + "}, xtick=data, enlarge x limits=0.05,",
       "  legend style={at={(0.5,1.02)}, anchor=south, legend columns=3, font=\\tiny, draw=none},",
       "  nodes near coords, every node near coord/.append style={font=\\tiny, rotate=90, anchor=west}, tick label style={font=\\scriptsize}, label style={font=\\scriptsize}]",
       f"\\addplot[fill=blue!70, draw=blue!60!black] coordinates {{{coords(med)}}};",
       f"\\addplot[fill=blue!25, draw=blue!40!black] coordinates {{{coords(mx)}}};",
       f"\\addplot[fill=red!25, draw=red!60!black] coordinates {{{coords(L)}}};",
       "\\legend{measured median DA, measured max DA (all sink jobs), bound $L_E$}", "\\end{axis}", "\\end{tikzpicture}"]
open(os.path.join(HERE, "fig_results_big2.tex"), "w", newline="\n").write("\n".join(res) + "\n")

# ---------------------------------------------------------------- gate map in the synthetic flood experiments (measured 10-21, 20:05-20:25)
ph = [k / 2 for k in range(20)]
expect = [384, 30, 30, 30, 30, 30, 30, 30, 1384, 884, 384, 30, 30, 30, 3384, 2884, 2384, 1884, 1384, 884]
idle = [354, 30, 29, 29, 30, 30, 29, 30, 1382, 878, 370, 29, 29, 29, 3370, 2879, 2384, 1876, 1381, 876]
c7 = [660, 275, 317, 248, 273, 303, 306, 299, 1674, 1177, 677, 320, 311, 305, 3663, 3118, 2678, 2177, 1677, 1130]
c7r = [669, 306, 319, 305, 318, 306, 319, 321, 1617, 1154, 551, 321, 321, 320, 3576, 3157, 2667, 2143, 1643, 1085]
c6 = [225, 269, 318, 318, 302, 220, 1351, 950, 453, 291, 272, 320, 3426, 2921, 2436, 1898, 1379, 938, 437, 304]
c6a = [321, 320, 246, 322, 320, 320, 1423, 949, 430, 320, 320, 322, 3451, 2910, 2441, 1931, 1436, 946, 424, 321]
fig, ax = plt.subplots(figsize=(11, 4.6))
ax.plot(ph, [x / 1e3 for x in expect], "k--", lw=1.2, label="expected from the installed gate list (open 0.6-4.0 and 5.6-7.0 ms)")
ax.plot(ph, [x / 1e3 for x in idle], "o-", color="tab:green", ms=4, label="idle testbed, right after the GCL install")
ax.plot(ph, [x / 1e3 for x in c7], "s-", color="tab:olive", ms=4, label="during a class-7 flood ES3->ES1 (50 frames/s)")
ax.plot(ph, [x / 1e3 for x in c7r], "^-", color="tab:cyan", ms=4, label="during a class-7 flood ES1->ES3")
ax.plot(ph, [x / 1e3 for x in c6], "o-", color="tab:red", ms=4, label="during a class-6 flood ES3->ES1 (50 frames/s)")
ax.plot(ph, [x / 1e3 for x in c6a], "x-", color="tab:purple", ms=5, label="40 s after the class-6 flood stopped")
ax.set_xlabel("phase of the probe frame in the 10-ms gate cycle (ms)"); ax.set_ylabel("probe delay ES3 -> ES1 (ms)")
ax.set_xticks(range(0, 10)); ax.grid(alpha=0.3); ax.legend(fontsize=8, loc="upper right")
ax.set_title("class-7 gate map measured with probes that bypass the host shaper: a class-6 flood shifts the whole map by -1.25 ms and it stays shifted", fontsize=10)
fig.tight_layout(); fig.savefig(os.path.join(HERE, "gatemap_flood.png"), dpi=140)
for f in ("frame_errors.png", "edge_veh_sf_hp.png"):
    shutil.copy(os.path.join(BIG2, "runs", "TBBIG2_22", f), os.path.join(HERE, f))
print("figures written")
