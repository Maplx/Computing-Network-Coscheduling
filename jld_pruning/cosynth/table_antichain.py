"""Markdown tables for ANTICHAIN.md Sec. 7 from figures/exp_antichain.json."""

from __future__ import annotations

import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

rows = json.loads((Path(__file__).resolve().parent / "figures" / "exp_antichain.json").read_text())
A = [r for r in rows if r["part"] == "A"]
B = [r for r in rows if r["part"] == "B"]

out = []
out.append("**Part A（暴力验证）**：%d 次比较（每次同时比较平铺输出和分块乘积），不一致 %d 次；精确 certified 数 ≠ 阈值形式 certified 数的实例 %d 个。"
           % (len(A), sum(1 for r in A if not r["same"]), sum(1 for r in A if r["cert_exact"] != r["cert"])))
out.append("")
out.append("| 实例类型 | 次数 | raw gjld | certified | 极小元（暴力 = 算法） | 候选/极小元 最大 | 算法最长 | 暴力最长 |")
out.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
groups = defaultdict(list)
for r in A:
    groups[r["label"]].append(r)
for label, rs in groups.items():
    ratios = [r["candidates"] / r["n_min_alg"] for r in rs if r["n_min_alg"]]
    out.append("| %s | %d | %d–%d | %d–%d | %d–%d | %s | %.0f ms | %.1f s |" % (
        label, len(rs), min(r["raw"] for r in rs), max(r["raw"] for r in rs),
        min(r["cert"] for r in rs), max(r["cert"] for r in rs),
        min(r["n_min_alg"] for r in rs), max(r["n_min_alg"] for r in rs),
        ("%.1f" % max(ratios)) if ratios else "–",
        max(r["t_alg"] for r in rs) * 1e3, max(r["t_bf"] for r in rs)))
out.append("")
out.append("**Part B（只跑算法，全本地，W = 1，L = Σ 不同周期）**")
out.append("")
out.append("单链，和 exp_prune_main / singlechain_enhanced_n5_10 相同的抽样（NONHARM，每个 N 10 条）：")
out.append("")
out.append("| N | 链数 | raw gjld（几何平均） | raw 最大 | 极小元 中位数 / 最大 | 候选 最大 | 时间 最大 | 截断 |")
out.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
for n in range(5, 9):
    rs = [r for r in B if r["label"] == f"chain N={n}"]
    if not rs:
        continue
    gm = 10 ** statistics.mean(r["raw_log10"] for r in rs)
    out.append("| %d | %d | %.2g | 1e%.1f | %d / %d | %d | %.1f s | %d |" % (
        n, len(rs), gm, max(r["raw_log10"] for r in rs), statistics.median(r["n_min"] for r in rs),
        max(r["n_min"] for r in rs), max(r["candidates"] for r in rs), max(r["t_alg"] for r in rs),
        sum(1 for r in rs if r["truncated"])))
out.append("")
out.append("分层 DAG（exp_dag 的形状，链 = 全部 source→sink 路径，最多 60 条），反链按块给出："
           "块 = 共享边的链的连通分量，整体反链 = 各块乘积：")
out.append("")
out.append("| 形状 | 任务 | 边 | 链 | job | hp | raw gjld | 块数 | 各块极小元数 | 乘积 | 候选 | 时间 | 截断 |")
out.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
for r in B:
    if not r["label"].startswith("dag"):
        continue
    sizes = r.get("factor_sizes", [])
    stxt = ", ".join(str(x) for x in sizes) if len(sizes) <= 8 else ", ".join(str(x) for x in sizes[:8]) + ", …"
    prod = r["n_min"]
    ptxt = ("%d" % prod) if prod < 1e6 else ("1e%.1f" % math.log10(prod))
    out.append("| %s | %d | %d | %d | %d | %d | 1e%.1f | %d | %s | %s | %d | %.1f s | %s |" % (
        r["label"][4:], len(r["per"]), r["edges"], r["chains"], r["jobs"], r["hp"], r["raw_log10"],
        r.get("components", 1), stxt, ptxt, r["candidates"], r["t_alg"], "是" if r["truncated"] else ""))
print("\n".join(out))
