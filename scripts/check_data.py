#!/usr/bin/env python3
"""Check static/data/paper-data.js against the paper: re-derive what can be re-derived and compare.

    python scripts/check_data.py

Reads the generated data file, the snapshots in scripts/sources and the paper (IMAGO_PAPER, as scripts/build.py),
and for the galleries the pictures in static/img/gallery, which are compared with the paper's figure PDFs.
Each line of the report is one check:

    ok    the data agree with the paper
    FAIL  the data disagree with the paper, or the paper has changed since the data were built (exit status 1)
    note  the paper itself is not consistent at this point, or a fact worth knowing; the page follows the tables
"""
from __future__ import annotations

import collections
import json
import re
import struct
import sys
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as B  # noqa: E402
import gallery as G  # noqa: E402

KEYS = B.BENCH_KEYS
MODELS = ("flux", "zimage", "sana")
FIVE_POINT = ("tcb", "lbt")
BASE = "Base (w/o RL)"
counts = {"ok": 0, "FAIL": 0, "note": 0}


def report(kind: str, message: str) -> None:
    counts[kind] += 1
    print(f"{kind:5s} {message}")


def check(condition: bool, message: str, detail: str = "") -> None:
    report("ok" if condition else "FAIL", message + (f"  [{detail}]" if detail and not condition else ""))


def close(a, b, tol: float) -> bool:
    return bool(np.all(np.abs(np.asarray(a, float) - np.asarray(b, float)) <= tol + 1e-9))


def within(lo: float, hi: float, value: float, ulp: float) -> bool:
    """Whether a printed value (rounded to `ulp`) is compatible with a quantity known to lie in [lo, hi]."""
    return lo - ulp / 2 - 1e-9 <= value <= hi + ulp / 2 + 1e-9


def labels(paper: B.Paper, name: str) -> list[tuple[str, float, float]]:
    """The text labels of a figure: (text, centre x, centre y) in points."""
    out = []
    for block in paper.pdf(name)[0].get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).strip()
            if text:
                x0, y0, x1, y1 = line["bbox"]
                out.append((text, (x0 + x1) / 2, (y0 + y1) / 2))
    return out


def in_order(found: list[tuple[str, float, float]], pattern: str, groups: int = 1) -> list[list[str]]:
    """The labels that match `pattern`, left to right, cut into `groups` at the widest horizontal gaps (the panels)."""
    hits = sorted((x, m.group(1)) for text, x, _ in found for m in [re.fullmatch(pattern, text)] if m)
    widest = sorted(range(1, len(hits)), key=lambda i: hits[i][0] - hits[i - 1][0], reverse=True)[:groups - 1]
    cuts = [0] + sorted(widest) + [len(hits)]
    return [[text for _, text in hits[i:j]] for i, j in zip(cuts, cuts[1:])]


def sentence(tex: str, pattern: str, where: str):
    m = re.search(pattern, tex, re.S)
    if m is None:
        report("FAIL", f"{where}: a sentence the check relies on is no longer in the paper (pattern {pattern!r})")
    return m


def mean_gain(scores, base) -> float:
    return float(np.mean(B.gains(scores, base)))


def row_name(r: dict) -> str:
    return r["name"] + (f" {r['size']}B" if r["size"] else "")


# ------------------------------------------------------------------------------------------------- Tab. 9
def main_table(P: dict, paper: B.Paper) -> None:
    groups = P["main"]["groups"]
    rows = [r for g in groups for r in g["rows"]]
    col = B.MAIN_COLS.index
    check(len(rows) == 30 and sum(r["imago"] for r in rows) == 4 and len(groups) == 7,
          "Tab. 9: 30 rows in 7 blocks, 26 baselines and four Imago models")
    check(P["main"]["cols"] == B.MAIN_COLS and P["main"]["decimals"] == [1, 2, 1, 1, 1, 1, 1, 1, 1, 2, 1, 1],
          "Tab. 9: columns and printed decimals")

    # Mean and the regime averages are means of the benchmark cells on a 0-100 scale (five-point benchmarks x 20).
    # The cells are rounded, so the printed average may differ by the rounding of the cells plus its own.
    parts = {"mean": KEYS, "shortAvg": KEYS[:3], "mediumAvg": KEYS[3:5], "longAvg": KEYS[5:]}
    for name, members in parts.items():
        tol = 0.05 + sum(0.1 if k in FIVE_POINT else 0.05 for k in members) / len(members)
        dev = {row_name(r): abs(np.mean([r["v"][col(k)] * (20 if k in FIVE_POINT else 1) for k in members])
                                - r["v"][col(name)]) for r in rows}
        worst = max(dev, key=dev.get)
        check(all(v <= tol + 1e-9 for v in dev.values()),
              f"Tab. 9: {name} is the mean of {'/'.join(members)} on the 0-100 scale in all 30 rows "
              f"(largest difference {dev[worst]:.3f} at {worst}; rounding allows {tol:.3f})",
              ", ".join(f"{k} {v:.2f}" for k, v in dev.items() if v > tol + 1e-9))

    wrong = [f"{r['name']}/{c}" for g in groups for j, c in enumerate(B.MAIN_COLS) for r in g["rows"]
             if r["bold"][j] != (r["v"][j] == max(o["v"][j] for o in g["rows"]))]
    check(not wrong, "Tab. 9: bold marks exactly the column maxima of each block, ties included", ", ".join(wrong))

    runs = {r["model"]: r["base"] for r in P["recipe"]}
    ok = sorted(runs) == sorted(r["name"] for r in rows if r["imago"])
    for g in groups:
        for r in (r for r in g["rows"] if r["imago"]):
            ok = ok and any(o["name"] == r["base"] and not o["imago"] for o in g["rows"])
            ok = ok and (runs.get(r["name"], "") + "-").startswith(r["base"] + "-")
    check(ok, "Tab. 9 and Tab. 24: each Imago row has its base model in the same block, as named in Tab. 24")

    mean = {r["name"]: r["v"][0] for r in rows}
    tex = paper.text("sections/method.tex")
    m = sentence(tex, r"state-of-the-art results at \$([\d.]+)\$ and \$([\d.]+)\$", "Sec. 7")
    if m:
        check([float(m.group(1)), float(m.group(2))] == [mean["Imago-6B"], mean["Imago-8B"]],
              f"Sec. 7 text: open-source state of the art at {m.group(1)} and {m.group(2)} = Mean of Imago-6B "
              "and Imago-8B")
    m = sentence(tex, r"trailing by only \$([\d.]+)\$ points", "Sec. 7")
    if m:
        check(close(float(m.group(1)), mean["Nano-Banana 2"] - mean["Imago-8B"], 1e-6),
              f"Sec. 7 text: Imago-8B trails Nano-Banana 2 by {m.group(1)} points")
    m = sentence(tex, r"against (\d+) competitive T2I baselines", "Sec. 7")
    if m:
        check(int(m.group(1)) == P["nModels"] == 26, f"Sec. 7 text: {m.group(1)} baselines = nModels")


def table_against_figure_data(P: dict, cross: dict) -> None:
    """The per-model benchmark scores behind Figs. 4-6 should round to the cells of Tab. 9."""
    rows = [r for g in P["main"]["groups"] for r in g["rows"] if not r["imago"]]
    differing, cells = [], 0
    for i, model in enumerate(cross["models"]):
        match = ([r for r in rows if model in (r["name"], f"{r['name']}-{r['size']}B")]
                 or [r for r in rows if model.startswith(r["name"] + "-")])
        if len(match) != 1:
            report("FAIL", f"Tab. 9: no single row for the evaluated model {model}")
            continue
        for k in KEYS:
            j = B.MAIN_COLS.index(k)
            cells += 1
            score, shown = cross["judge"][k][i], match[0]["v"][j]
            if abs(score - shown) > 0.5 * 10 ** -P["main"]["decimals"][j] + 1e-9:
                differing.append(f"{model} {k}: Tab. 9 {shown}, figure data {score:g}")
    report("note" if differing else "ok",
           f"Tab. 9 against the per-model scores behind Figs. 4-6: {cells - len(differing)} of {cells} cells are the "
           "score rounded to the printed decimals" + ("; the others: " + "; ".join(differing) if differing else ""))


# -------------------------------------------------------------------------------------------------- Sec. 3
def evaluation(P: dict, paper: B.Paper, cross: dict) -> None:
    benches = P["benchmarks"]
    check([b["key"] for b in benches] == KEYS and P["nModels"] == len(cross["models"]) == 26,
          "7 benchmarks in the paper's order, 26 models")
    check(all((b["words"] < 100) == (b["regime"] == "short") and (b["words"] > 300) == (b["regime"] == "long")
              for b in benches), "Tab. 11: regimes follow the mean prompt length (< 100, 100-300, > 300 words)")
    check(all(close(b["mean"], np.mean(cross["judge"][b["key"]]) / b["norm"], 5e-5) for b in benches),
          "Fig. 4 right: benchmarks[].mean = mean benchmark score of the 26 models / normalization of Tab. 11")
    tex = paper.text("sections/evaluation.tex")
    m = sentence(tex, r"range from ([\d.]+) to ([\d.]+) on short-prompt benchmarks and from ([\d.]+) to ([\d.]+) "
                      r"on long-prompt", "Sec. 3")
    if m:
        spans = []
        for regime in ("short", "long"):
            means = [b["mean"] for b in benches if b["regime"] == regime]
            spans += [f"{min(means):.2f}", f"{max(means):.2f}"]
        check(spans == list(m.groups()), f"Sec. 3 text: mean scores {m.group(1)} to {m.group(2)} on short-prompt "
              f"and {m.group(3)} to {m.group(4)} on long-prompt benchmarks", str(spans))

    pref = P["prefEval"]
    found = labels(paper, "reward_alignment_pairgrid")
    shown = sorted(float(v) for v in in_order(found, r"r = ([\d.]+)")[0])
    check(shown == sorted(p["r"] for p in pref["pair"]), f"Fig. 4 left: the six printed r {shown}")
    names = [l for l in found if l[0] in pref["names"]]
    bars = {min(names, key=lambda l: (abs(l[2] - y), -l[1]))[0]: float(text)      # the name on the bar's line
            for text, _, y in found if re.fullmatch(r"0\.\d\d", text)}
    check(bars == pref["rbar"], f"Fig. 4 left: the four printed r-bar {bars}")
    for a in pref["names"]:
        own = [p["r"] for p in pref["pair"] if a in (p["a"], p["b"])]
        check(len(own) == 3 and close(np.mean(own), pref["rbar"][a], 0.0101),
              f"Fig. 4 left: r-bar of {a} is the mean of its three r (to their rounding)")
    m = sentence(tex, r"\(\$\\bar\{r\}\s*=\s*([\d.]+)\$\), whereas the remaining models exhibit higher average "
                      r"correlations \(\$\\bar\{r\}\s*=\s*([\d.]+)\$ to \$([\d.]+)\$, with pairwise correlations "
                      r"reaching \$r\s*=\s*([\d.]+)\$\)", "Sec. 3")
    if m:
        rest = [v for k, v in pref["rbar"].items() if k != "PickScore"]
        check([float(x) for x in m.groups()] == [pref["rbar"]["PickScore"], min(rest), max(rest),
                                                 max(p["r"] for p in pref["pair"])],
              f"Sec. 3 text: PickScore has the lowest r-bar ({m.group(1)}); the others range from {m.group(2)} "
              f"to {m.group(3)}, and the largest pairwise r is {m.group(4)}")


# -------------------------------------------------------------------------------------------------- Sec. 4
def reward(P: dict, paper: B.Paper, cross: dict) -> None:
    A, F, S, rl = P["rewardAlign"], P["families"], P["scaling"], P["rewardRL"]
    check(all(len(A["points"][k]) == 26 for k in KEYS) and len(A["rewards"]) == 6,
          "Fig. 5: 26 points per benchmark for six rewards")
    again = {name: [B.pearson([p["x"][name] for p in A["points"][k]], [p["y"] for p in A["points"][k]]) for k in KEYS]
             for name in A["rewards"]}
    check(all(close(again[name], A["r"][name], 2e-3) for name in A["rewards"]),
          "Fig. 5: r recomputed from the plotted points equals rewardAlign.r")
    tab3 = {b["name"]: b for b in S["backbones"]}
    check(A["r"]["ProbScore"] == F["r"]["Qwen3.5-9B"] == tab3["Qwen3.5-9B"]["r"],
          "Fig. 5 ProbScore r = Fig. 6 Qwen3.5-9B r = Tab. 3 Qwen3.5-9B row")
    check(F["r"]["GLM-5.3-Flash"] == tab3["GLM-5.3-Flash"]["r"], "Fig. 6 GLM-5.3-Flash r = Tab. 3 GLM-5.3-Flash row")
    report("note", f"Fig. 6: the lowest correlation of Gemma-4-E4B-it is r = {min(F['r']['Gemma-4-E4B-it'])} "
                   f"({KEYS[int(np.argmin(F['r']['Gemma-4-E4B-it']))]}); it is not printed anywhere in the paper")
    wrong = []
    for name, row in tab3.items():
        r = [B.pearson(cross["probscore"][name][k], cross["judge"][k]) for k in KEYS]
        if [round(v, 3) for v in r] != row["r"] or round(float(np.mean(r)), 3) != row["meanR"]:
            wrong.append(name)
    check(not wrong, "Tab. 3: the 35 correlations and 5 means are reproduced from the per-model scores to three "
                     "decimals", ", ".join(wrong))
    tex = paper.text("sections/reward.tex")
    m = sentence(tex, r"mean Pearson correlations between ([\d.]+) and ([\d.]+)\. The 4B backbone already achieves "
                      r"a mean correlation of \$r\s*=\s*([\d.]+)\$", "Sec. 4.3")
    if m:
        means = [b["meanR"] for b in S["backbones"]]
        check([float(x) for x in m.groups()] == [min(means), max(means), tab3["Qwen3.5-4B"]["meanR"]],
              f"Sec. 4.3 text: mean r between {m.group(1)} and {m.group(2)}, {m.group(3)} for the 4B backbone")

    for key in ("flux", "zimage"):
        scores = rl[key]["scores"]
        check(P["spectra"][key]["ProbScore"] == [round(g, 2) for g in B.gains(scores["ProbScore"], scores[BASE])],
              f"Fig. 7 {key}: the ProbScore gains are those of Tab. 1's ProbScore row over its base row")
        for box, row in (("Base", BASE), ("9B", "ProbScore")):
            native = [v / 100 * 4 + 1 if k in FIVE_POINT else v for k, v in zip(KEYS, S[key][box])]
            check(close(native, scores[row], 0.0051),
                  f"Fig. 8 {key}: the {box} box holds the scores of Tab. 1's {row} row (to the table's rounding)")
        check(all(close(list(S["box"][key][n].values()), np.percentile(S[key][n], [0, 25, 50, 75, 100]), 2e-3)
                  for n in S["box"][key]), f"Fig. 8 {key}: the five-number summaries follow from the plotted scores")
    report("note", "Fig. 8 puts the two five-point benchmarks on its 0-100 scale as (s - 1) / 4 x 100, while Tab. 11 "
                   "normalizes them as s / 5; scaling holds the values as plotted")


# -------------------------------------------------------------------------------------------------- Sec. 5
def corpus(P: dict, paper: B.Paper) -> None:
    rl, length, cur = P["rewardRL"], P["promptLength"], P["curriculum"]
    printed = in_order(labels(paper, "curriculum_reset"), r"(\d+\.\d\d)", 2)
    long_, best = cur["schedules"].index("Imago-Long"), cur["schedules"].index("Short → Long")
    for key, panel in zip(("flux", "zimage"), printed):
        scores = rl[key]["scores"]
        check(length[key]["Imago-Long"] == scores["ProbScore"] and length[key][BASE] == scores[BASE],
              f"Tab. 4 {key}: the Imago-Long and base rows are Tab. 1's ProbScore and base rows")
        single, two = cur[key]["single"], cur[key]["two"]
        shown = [float(v) for v in panel]
        check(shown[0::2] == single and shown[1::2] == two,
              f"Fig. 11 {key}: curriculum holds the ten numbers printed on the bars")
        for name in ("Imago-Short", "Imago-Long"):
            value, derived = single[cur["schedules"].index(name)], mean_gain(length[key][name], length[key][BASE])
            check(close(derived, value, 0.02), f"Fig. 11 {key}: single-stage {name} ({value}) is the mean relative "
                  f"gain of Tab. 4's {name} row ({derived:.2f} from the rounded cells)")
        check(all(t > s for s, t in zip(single, two)) and max(two) == two[best],
              f"Fig. 11 {key}: two-stage is higher for all five schedules; Short → Long is the best two-stage one")
        check(P["designGain"][key]["Balanced"][4] == single[long_],
              f"Fig. 10 {key}: Overall of the Balanced design = single-stage Imago-Long of Fig. 11")
    check(P["designGain"]["designs"] == ["Balanced", "Attribute-Centric", "Entity-Centric", "Relation-Centric"]
          and [d["key"] for d in P["designs"]["designs"]] == ["seed", "balanced", "entity", "attribute", "relation"],
          "Figs. 9 and 10: the seed prompt and the four designs")
    m = re.search(r"1\d\d,\d\d\d", paper.text("sections/appendix/dataset_construction.tex"))
    if m:
        report("note", f"size of Imago-Short: {P['corpus']['funnel'][2]['n']} in Sec. 5.1, {m.group(0)} in Appendix C")


# -------------------------------------------------------------------------------------------------- Sec. 6
def sampling(P: dict, paper: B.Paper) -> None:
    T, D, C, rl = P["tree"], P["dave"], P["combined"], P["rewardRL"]
    tab5, tab7 = T["table"], D["table"]
    for key in MODELS:
        base = tab5[key][BASE]["scores"]
        if key in rl:
            check(base == rl[key]["scores"][BASE], f"Tab. 5 {key}: the base row is Tab. 1's")
        for tab, rows, ref in (("Tab. 5", tab5[key], base), ("Tab. 7", tab7[key], base),
                               ("Tab. 8", C[key], C[key]["Independent"]["scores"])):
            dev = [abs(mean_gain(r["scores"], ref) - r["gain"]) for r in rows.values() if r["gain"] is not None]
            check(max(dev) <= 0.02, f"{tab} {key}: Mean Gain is the mean relative gain of the seven scores "
                  f"(largest difference {max(dev):.3f}, from the rounded cells)")
        check(C[key]["Tree"]["scores"] == tab5[key]["Tree Sampling"]["scores"]
              and C[key]["Independent"]["scores"] == tab5[key]["Independent Sampling"]["scores"],
              f"Tab. 8 {key}: the Independent and Tree rows are those of Tab. 5")
        ind5, ind7 = tab5[key]["Independent Sampling"], tab7[key]["Independent Sampling"]
        if ind5 == ind7:
            report("ok", f"Tab. 7 {key}: the independent-sampling row is the one of Tab. 5")
        else:
            report("note", f"Tab. 7 {key}: the independent-sampling row (gain {ind7['gain']}) is not the one of "
                           f"Tab. 5 (gain {ind5['gain']}); each study trains its own baseline")
        init, h = D["init"][key], 0.0005                  # values are printed to three decimals, changes to 0.1%
        check(all(within(((b - h) / (a + h) - 1) * 100, ((b + h) / (a - h) - 1) * 100, init[gain], 0.1)
                  for (a, b), gain in ((init["div"], "divGain"), (init["prob"], "probGain"))),
              f"Tab. 6 {key}: the printed changes ({init['divGain']:+}%, {init['probGain']:+}%) are compatible with "
              "the printed values")
        curves = T["speedup"][key]
        check(close(curves["independent"][-1][1], ind5["gain"], 0.0051)
              and close(curves["tree"][-1][1], tab5[key]["Tree Sampling"]["gain"], 0.0051),
              f"Fig. 15 {key}: both curves end at the Mean Gain of Tab. 5")
        n, c, d = T["norm"][key], D["collapse"][key], D["norm"][key]
        check(len(n["steps"]) == len(n["reward"]["plain"]) == len(n["reward"]["reg"])
              and len(n["rhoSteps"]) == len(n["rho"]["plain"]) == len(n["rho"]["reg"])
              and len(c["steps"]) == len(c["reward"]) == len(c["diversity"])
              and len(d["steps"]) == len(d["rho"]["plain"]) == len(d["rho"]["reg"]),
              f"Figs. 14, 17, 18 {key}: every curve has one value per step")

    tex = paper.text("sections/alg.tex")
    faster = [float(v) for v in in_order(labels(paper, "branch_speedup"), r"([\d.]+)× faster")[0]]
    check(faster == [T["speedup"][k]["faster"] for k in MODELS],
          f"Fig. 15: the printed speed-ups {faster} follow from the curves")
    m = sentence(tex, r"\$([\d.]+)\\times\$ to \$([\d.]+)\\times\$ faster", "Sec. 6.2")
    if m:
        check([float(m.group(1)), float(m.group(2))] == [min(faster), max(faster)],
              f"Sec. 6.2 text: {m.group(1)}x to {m.group(2)}x faster in GPU hours = the range of Fig. 15")
    per_step, tab8 = [T["perStep"][k] for k in MODELS], [C[k]["Tree"]["speedup"] for k in MODELS]
    m = sentence(tex, r"\$([\d.]+)\\times\$ to \$([\d.]+)\\times\$ (?:unregularized )?per-step speedup", "Sec. 6.2")
    if m:
        check([float(m.group(1)), float(m.group(2))] == [min(per_step), max(per_step)],
              f"Sec. 6.2 text: {m.group(1)}x to {m.group(2)}x per step = the range of Tab. 18")
    if tab8 != per_step:
        report("note", f"per-step speed-up of tree sampling: {per_step} in Tab. 18 (no NormReg), {tab8} in Tab. 8 "
                       "(each model's NormReg setting)")

    drops = [int(v) for v in in_order(labels(paper, "branch_grad_var"), r"[−-](\d+)% variance")[0]]
    check(drops == [T["gradvar"][k]["reduction"] for k in MODELS],
          f"Fig. 16: the printed variance reductions {drops} follow from the ellipses")
    ends = in_order(labels(paper, "branch_instability_ng"), r"(\d\.\d\d)", 3)
    want = [sorted(f"{v:.2f}" for kind in ("rho", "reward") for v in T["norm"][k]["end"][kind].values())
            for k in MODELS]
    check([sorted(e) for e in ends] == want, f"Fig. 14: the numbers printed at the line ends {want}")
    ends = in_order(labels(paper, "norm_ratio"), r"(\d\.\d\d)", 3)        # one panel also has two-decimal tick labels
    want = [[f"{v:.2f}" for v in D["norm"][k]["end"].values()] for k in MODELS]
    check(all(all(v in panel for v in w) for panel, w in zip(ends, want)),
          f"Fig. 18: the numbers printed at the line ends {want}")

    def wins(a: dict, b: dict) -> int:
        return sum(x > y for x, y in zip(a["scores"], b["scores"]))

    report("note", "benchmarks (of 7) on which tree sampling is above independent sampling in Tab. 5: "
           + ", ".join(f"{k} {wins(tab5[k]['Tree Sampling'], tab5[k]['Independent Sampling'])}" for k in MODELS))
    m = re.search(r"On SANA-1\.5-1\.6B.*?outperforms independent sampling on (\w+)(?: of)? seven benchmarks", tex,
                  re.S)
    if m:
        table = wins(C["sana"]["Tree + DAVE"], C["sana"]["Independent"])
        same = {"five": 5, "six": 6, "seven": 7, "all": 7}.get(m.group(1)) == table
        report("ok" if same else "note", f"Sec. 6.4 text: on SANA-1.5-1.6B the combined sampler outperforms "
               f"independent sampling on {m.group(1)} of the seven benchmarks; in Tab. 8 Tree + DAVE is higher on "
               f"{table}")


# ------------------------------------------------------------------------------------- Fig. 1 and the images
def teaser(P: dict) -> None:
    rows = [r for g in P["main"]["groups"] for r in g["rows"]]
    points = P["teaser"]["points"]

    def row_of(p: dict) -> dict | None:
        size = None if p["kind"] == "proprietary" else p["sizeB"]
        match = [r for r in rows if r["name"] == p["row"] and r["size"] == size]
        return match[0] if len(match) == 1 else None

    wrong = [p["name"] for p in points if row_of(p) is None or row_of(p)["v"][0] != p["y"]]
    check(not wrong and len(points) == 25,
          "Fig. 1: each of the 25 points sits at the Mean of its row in Tab. 9 (same size)", ", ".join(wrong))
    best = max(r["v"][0] for g in P["main"]["groups"] if g["title"] != "Proprietary Model" for r in g["rows"])
    sota = P["teaser"]["sota"]
    check(sota["y"] == best and sota["label"].endswith(str(best)),
          f"Fig. 1: the open-source SOTA line is at the best open-source Mean of Tab. 9 ({best})")
    bases = {p["row"]: p["name"] for p in points if p["kind"] == "base"}
    arrows = {(a["from"], a["to"]) for a in P["teaser"]["arrows"]}
    check(arrows == {(bases.get(r["base"]), r["name"]) for r in rows if r["imago"]},
          "Fig. 1: the four arrows run from each Imago model's base model to the Imago model")
    lo, hi = P["teaser"]["yRange"]
    check(all(0 <= p["x"] <= 1 and lo < p["y"] < hi for p in points), "Fig. 1: every point lies inside the axes")
    drawn = {(p["row"], None if p["kind"] == "proprietary" else p["sizeB"]) for p in points}
    report("note", f"Fig. 1 draws {len(points)} of the 30 rows of Tab. 9; not drawn: "
           + ", ".join(row_name(r) for r in rows if (r["name"], r["size"]) not in drawn))


def images(P: dict) -> None:
    wrong = [d["img"] + " is missing" for d in P["designs"]["designs"] if not (B.WEB / d["img"]).is_file()]
    check(not wrong, "images: the five images of Fig. 9", "; ".join(wrong))
    check("qual" not in P and not (B.WEB / "static" / "img" / "qual").exists(),
          "the figures rendered as whole pages (qual, static/img/qual) are gone; the galleries replace them")


# ------------------------------------------------------------------------- Figs. 3 and 21-27: the galleries
GALLERY_TILES = {"hero": 14, "reward": 30, "regimes": 18, "errors": 24,
                 "appeal2b": 20, "appeal4b": 20, "appeal6b": 20, "appeal8b": 20}
FIG_NO = {"hero": "Fig. 3", "reward": "Fig. 21", "regimes": "Fig. 22", "errors": "Fig. 23",
          "appeal2b": "Fig. 24", "appeal4b": "Fig. 25", "appeal6b": "Fig. 26", "appeal8b": "Fig. 27"}
SHOWN = 12.0      # largest difference between a tile's file and the rendered page (see `seen`)


def webp_chunks(path: Path) -> list[str]:
    """The chunks of a WebP file; 'VP8 ' or 'VP8L' alone is picture data without EXIF, ICC profile or XMP."""
    data = path.read_bytes()
    out, i = [], 12
    while data[:4] == b"RIFF" and data[8:12] == b"WEBP" and i + 8 <= len(data):
        size = struct.unpack("<I", data[i + 4:i + 8])[0]
        out.append(data[i:i + 4].decode("latin1"))
        i += 8 + size + (size & 1)
    return out


def drawn(page) -> tuple[int, int, int]:
    """Counted in a figure's PDF without looking at its tiles: rectangles stroked in the figure's red, and the small
    round shapes filled in the red of the cross badge and in the blue of the check badge."""
    def painted(paint, colour) -> bool:
        return paint is not None and all(abs(a - b) < 0.02 for a, b in zip(paint, colour))

    boxes = crosses = checks = 0
    for g in page.get_drawings():
        r = g["rect"]
        circle = abs(r.width - r.height) < 0.3 and r.width < 14 and all(item[0] == "c" for item in g["items"])
        boxes += painted(g.get("color"), G.RED) and g.get("fill") is None and [i[0] for i in g["items"]] == ["re"]
        crosses += circle and painted(g.get("fill"), G.RED)
        checks += circle and painted(g.get("fill"), G.BLUE)
    return boxes, crosses, checks


def overlays(page) -> list:
    """What a figure draws besides its pictures, as rectangles: lines of text, shapes, and for an outlined rectangle
    its four sides."""
    out = [pymupdf.Rect(line["bbox"]) for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])]
    for g in page.get_drawings():
        r, w = g["rect"], (g.get("width") or 0) / 2 + 0.3
        if g.get("fill") is None and [i[0] for i in g["items"]] == ["re"]:
            out += [pymupdf.Rect(r.x0 - w, y - w, r.x1 + w, y + w) for y in (r.y0, r.y1)]
            out += [pymupdf.Rect(x - w, r.y0 - w, x + w, r.y1 + w) for x in (r.x0, r.x1)]
        else:
            out.append(pymupdf.Rect(r.x0 - w, r.y0 - w, r.x1 + w, r.y1 + w))
    return out


def seen(page, rect, drawn_over: list, picture: Image.Image) -> float:
    """How far a picture is from what the rendered page shows in `rect`: G.difference (mean absolute difference at
    64 px) over the pixels that nothing else is drawn on. The page's own rendering of a small embedded image differs
    from that image by up to 4; a tile's file by up to 8; another picture by 22 or more."""
    pix = page.get_pixmap(matrix=pymupdf.Matrix(8, 8), clip=rect, alpha=False)
    page_shows = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    w, h = G.fit(page_shows.size, G.COMPARE_SIDE)
    free = np.ones((h, w), dtype=bool)
    for o in drawn_over:
        cut = o & rect
        if not cut.is_empty and abs(cut) < 0.5 * abs(rect):          # not the page's background
            x0, x1 = (cut.x0 - rect.x0) / rect.width * w, (cut.x1 - rect.x0) / rect.width * w
            y0, y1 = (cut.y0 - rect.y0) / rect.height * h, (cut.y1 - rect.y0) / rect.height * h
            free[max(int(y0) - 1, 0):int(np.ceil(y1)) + 1, max(int(x0) - 1, 0):int(np.ceil(x1)) + 1] = False
    a, b = (np.asarray(im.convert("RGB").resize((w, h), Image.LANCZOS), dtype=np.int16)
            for im in (page_shows, picture))
    return float(np.abs(a - b).mean(axis=2)[free].mean()) if free.any() else float("inf")


def text_sizes(page) -> tuple[int, int]:
    """Characters (without spaces) of a figure's prompts, and of their highlighted phrases, counted in the PDF."""
    total = red = 0
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for s in line["spans"]:
                if "Italic" in s["font"]:
                    n = len("".join(s["text"].split()))
                    total, red = total + n, red + n * (s["color"] == 0xDB2121)
    return total, red


def gallery(P: dict, paper: B.Paper) -> None:
    if "gallery" not in P:
        report("FAIL", "galleries: paper-data.js has no gallery; run scripts/build.py")
        return
    gal = P["gallery"]
    entries = G.tile_entries(gal)
    per_fig = collections.Counter(G.tile_id(e).split("/")[0] for e in entries)
    check(dict(per_fig) == GALLERY_TILES and len({e["src"] for e in entries}) == len(entries) == 166,
          "galleries: 166 tiles: " + ", ".join(f"{FIG_NO[k]} {n}" for k, n in GALLERY_TILES.items()),
          str(dict(per_fig)))

    # The shape of each gallery.
    pairs = {"hero": gal["hero"]["pairs"],
             "regimes": [p for g in gal["regimes"]["groups"] for p in g["pairs"]],
             "errors": [p for g in gal["errors"]["groups"] for p in g["pairs"]],
             **{f"appeal{k}": a["pairs"] for k, a in gal["appeal"].items()}}
    check({k: len(v) for k, v in pairs.items()} == {"hero": 7, "regimes": 9, "errors": 12, "appeal2b": 10,
                                                    "appeal4b": 10, "appeal6b": 10, "appeal8b": 10}
          and [len(g["pairs"]) for g in gal["regimes"]["groups"]] == [3, 3, 3]
          and [len(g["pairs"]) for g in gal["errors"]["groups"]] == [3, 3, 3, 3],
          "galleries: 7 pairs in Fig. 3, three bands of three pairs in Fig. 22, four error types of three pairs in "
          "Fig. 23, ten pairs in each of Figs. 24-27")
    wrong = [f"{k} pair {i + 1}" for k, ps in pairs.items() for i, p in enumerate(ps)
             if not (p["base"]["role"] == "base" and p["ours"]["role"] == "ours" and p["base"]["label"]
                     and p["ours"]["label"] and p["base"]["rect"][2:] == p["ours"]["rect"][2:]
                     and (p["base"]["rect"][0], p["base"]["rect"][1]) < (p["ours"]["rect"][0], p["ours"]["rect"][1]))]
    check(not wrong, "galleries: every pair has its base tile and its Imago tile, labelled, of the same size, the "
                     "base tile to the left or above", ", ".join(wrong))
    base_of = {r["model"]: r["base"] for r in P["recipe"]}
    wrong = [f"{k}: {p['base']['label']} / {p['ours']['label']}" for k, ps in pairs.items() for p in ps
             if not base_of.get(p["ours"]["label"], "?").startswith(p["base"]["label"])]
    check(not wrong, "galleries: every pair shows an Imago model beside its own base model (Tab. 24; the labels "
                     "shorten SANA-1.5-1.6B and FLUX.2-Klein-Base-4B)", "; ".join(wrong))
    per_model = {k: collections.Counter(p["ours"]["label"] for p in pairs[k]) for k in ("hero", "regimes", "errors")}
    report("note", "pairs per Imago model: " + "; ".join(
        f"{FIG_NO[k]} " + ", ".join(f"{m} {n}" for m, n in sorted(c.items())) for k, c in per_model.items()))
    check(all(a["model"] == f"Imago-{k.upper()}" and a["base"] == base_of.get(a["model"])
              and all(p["ours"]["label"] == a["model"] for p in a["pairs"]) for k, a in gal["appeal"].items()),
          "Figs. 24-27: model and base model as in the captions and in Tab. 24: "
          + ", ".join(f"{a['model']} / {a['base']}" for a in gal["appeal"].values()))

    cols = gal["reward"]["columns"]
    groups = [g for c in cols for g in c["groups"]]
    check([len(c["groups"]) for c in cols] == [3, 3] and all(c["title"] for c in cols)
          and all([t["label"] for t in g["tiles"]] == G.REWARDS and all(t["role"] == "reward" for t in g["tiles"])
                  for g in groups),
          f"Fig. 21: two columns ({' / '.join(c['title'] for c in cols)}) of three groups; every group shows "
          f"{', '.join(G.REWARDS)}")
    check(all([t["verdict"] for t in g["tiles"]] == [None, None, None, "bad", "good"]
              and [len(t["boxes"]) for t in g["tiles"]] == [0, 0, 0, 1, 0] for g in groups),
          "Fig. 21: in every group HPSv3 carries the cross and one red box, ProbScore the check")
    check(all(g["model"] in base_of.values() for g in groups),
          "Fig. 21: the base model named beside each group is one of Tab. 24: "
          + ", ".join(g["model"] for g in groups))
    frames = [g["tiles"][3]["boxes"][0] for g in groups if g["tiles"][3]["boxes"][0][2] > 0.95
              and g["tiles"][3]["boxes"][0][3] > 0.95]
    report("note", f"Fig. 21: in {len(frames)} of {len(groups)} groups the red box frames the whole HPSv3 tile (the "
                   f"groups of '{cols[1]['title']}'); it is kept as a box of nearly the tile's size")
    check([g["regime"] for g in gal["regimes"]["groups"]] == G.REGIMES
          and [g["bench"] for g in gal["regimes"]["groups"]] == [b["name"] for b in P["benchmarks"]
                                                                  if b["key"] in ("tiif", "core", "lbt")]
          and [b["regime"] for b in P["benchmarks"] if b["key"] in ("tiif", "core", "lbt")] == G.REGIMES,
          "Fig. 22: the bands are short, medium and long, each named after a benchmark of that regime in Tab. 11: "
          + ", ".join(g["bench"] for g in gal["regimes"]["groups"]))
    check(all(p["base"]["boxes"] and p["ours"]["boxes"] for p in pairs["regimes"]),
          "Fig. 22: both tiles of every pair carry a red box")
    check([g["n"] for g in gal["errors"]["groups"]] == ["01", "02", "03", "04"]
          and all(g["title"] for g in gal["errors"]["groups"])
          and all(p["base"]["verdict"] == "bad" and p["ours"]["verdict"] == "good" for p in pairs["errors"]),
          "Fig. 23: four numbered error types (" + ", ".join(g["title"] for g in gal["errors"]["groups"])
          + "); every base tile carries the cross, every Imago tile the check")
    for k in ("regimes", "errors"):
        first = [g["pairs"][0]["base"]["rect"][2] > 1.3 * max(p["base"]["rect"][2] for p in g["pairs"][1:])
                 for g in gal[k]["groups"]]
        check(all(first), f"{FIG_NO[k]}: the first pair of every group is its large one")

    # Labels, prompts, boxes and badges against the PDFs, counted without the structure.
    prompts = {"reward": [g["prompt"] for g in groups], "regimes": [p["prompt"] for p in pairs["regimes"]],
               "errors": [p["prompt"] for p in pairs["errors"]]}
    for key, name in G.FIGURES.items():
        page = paper.pdf(name)[0]
        mine = [e for e in entries if G.tile_id(e).startswith(key + "/")]
        found = [text for text, _, _ in labels(paper, name)]
        missing = [e["label"] for e in mine if not e["label"] or e["label"] not in found]
        boxes, bad, good = (sum(len(e["boxes"]) for e in mine), sum(e["verdict"] == "bad" for e in mine),
                            sum(e["verdict"] == "good" for e in mine))
        in_pdf = drawn(page)
        ok = not missing and (boxes, bad, good) == in_pdf
        message = (f"{FIG_NO[key]}: every tile carries a label printed in the figure; {boxes} red boxes, {bad} "
                   f"crosses and {good} checks as drawn in the PDF")
        if key in prompts:
            text = ["".join("".join(seg["t"].split()) for seg in pr) for pr in prompts[key]]
            red = ["".join("".join(seg["t"].split()) for seg in pr if seg["hl"]) for pr in prompts[key]]
            sizes = text_sizes(page)
            ok = ok and all(text) and (sum(map(len, text)), sum(map(len, red))) == sizes
            message += (f"; {len(text)} prompts, none empty, with the {sizes[0]} characters of the figure's italic "
                        f"text, {sizes[1]} of them highlighted")
            plain = [i + 1 for i, r in enumerate(red) if not r]
            if plain:
                report("note", f"{FIG_NO[key]}: no phrase is highlighted in prompt {', '.join(map(str, plain))} (in "
                               "reading order of the data); the figure prints it plain")
        check(ok, message, f"labels not printed: {missing}; data {(boxes, bad, good)}, PDF {in_pdf}")

    # Geometry.
    stated = {"hero": gal["hero"]["aspect"], **{f"appeal{k}": a["aspect"] for k, a in gal["appeal"].items()}}
    pages = {key: paper.pdf(G.FIGURES[key])[0].rect for key in stated}
    check(all(abs(stated[k] - pages[k].width / pages[k].height) < 6e-4 for k in stated),
          "Fig. 3 and Figs. 24-27: aspect is the page's width / height: "
          + ", ".join(sorted({f"{v:g}" for v in stated.values()}, reverse=True)))
    wrong = [G.tile_id(e) for e in entries
             if not (all(0 <= v <= 1 for v in e["rect"]) and e["rect"][0] + e["rect"][2] <= 1.0005
                     and e["rect"][1] + e["rect"][3] <= 1.0005
                     and all(len(b) == 4 and min(b) >= 0 and b[2] > 0 and b[3] > 0 and b[0] + b[2] <= 1.0005
                             and b[1] + b[3] <= 1.0005 for b in e["boxes"]))]
    check(not wrong, f"galleries: every tile lies on its page and all {sum(len(e['boxes']) for e in entries)} red "
                     "boxes lie inside their tiles (fractions in [0, 1])", ", ".join(wrong))
    overlap = []
    for key in G.FIGURES:
        mine = [e for e in entries if G.tile_id(e).startswith(key + "/")]
        for i, a in enumerate(mine):
            for b in mine[i + 1:]:
                w = min(a["rect"][0] + a["rect"][2], b["rect"][0] + b["rect"][2]) - max(a["rect"][0], b["rect"][0])
                h = min(a["rect"][1] + a["rect"][3], b["rect"][1] + b["rect"][3]) - max(a["rect"][1], b["rect"][1])
                if w > 2e-4 and h > 2e-4:
                    overlap.append(f"{G.tile_id(a)} and {G.tile_id(b)}")
    check(not overlap, "galleries: no two tiles of a figure overlap", ", ".join(overlap))

    # The files: present, of the stated size, pixels only, and showing what the PDF shows.
    data, tiles = G.structure(paper)
    by_name = {name: (fig, tile) for _, name, fig, tile in tiles}
    wrong, sizes, worst, shown, lowres, drawn_over = [], collections.defaultdict(list), {}, {}, [], {}
    for e in entries:
        name = G.tile_id(e)
        key = name.split("/")[0]
        src, full = B.WEB / e["src"], B.WEB / e["full"]
        if e["src"] != f"{G.DIR}/{name}.webp" or e["full"] != f"{G.DIR}/{name}@2x.webp" or name not in by_name:
            wrong.append(f"{name}: file names")
            continue
        if not (src.is_file() and full.is_file()):
            wrong.append(f"{name}: a file is missing")
            continue
        fig, tile = by_name[name]
        picture = G.embedded(fig, tile)
        with Image.open(src) as a, Image.open(full) as b:
            if not (a.size == (e["w"], e["h"]) and max(a.size) <= G.SRC_SIDE and max(b.size) <= G.FULL_SIDE
                    and (a.size, b.size) == G.file_sizes(b.size) and a.format == b.format == "WEBP"):
                wrong.append(f"{name}: sizes {a.size} and {b.size}, stated {e['w']}x{e['h']}")
            if not all(webp_chunks(f) in (["VP8 "], ["VP8L"]) for f in (src, full)):
                wrong.append(f"{name}: a file holds more than its pixels")
            if (b.size != G.file_sizes(picture.size)[1]) if e["lowres"] else (
                    b.width * b.height < picture.width * picture.height and max(b.size) < G.FULL_SIDE):
                wrong.append(f"{name}: lowres is {e['lowres']}, its full file {b.size}, the embedded picture "
                             f"{picture.size}")
            lowres += [name] if e["lowres"] else []
            sizes[key].append((max(picture.size), max(b.size), max(a.size)))
            diff = max(G.difference(a, picture), G.difference(b, picture))
            worst[key] = max(worst.get(key, (0, "")), (diff, name))
            # What a reader sees: the page rendered at the tile's rectangle, against the file.
            page = fig.doc[0]
            if id(fig) not in drawn_over:
                drawn_over[id(fig)] = overlays(page)
            r = pymupdf.Rect(e["rect"][0] * fig.width, e["rect"][1] * fig.height,
                             (e["rect"][0] + e["rect"][2]) * fig.width, (e["rect"][1] + e["rect"][3]) * fig.height)
            shown[key] = max(shown.get(key, (0, "")), (seen(page, r, drawn_over[id(fig)], a), name))
    check(not wrong, f"galleries: both files of all {len(entries)} tiles exist with the stated size (at most "
                     f"{G.SRC_SIDE} px and {G.FULL_SIDE} px on the long side) and hold pixels only", "; ".join(wrong))
    unused = G.unused_files(gal)
    check(not unused, "galleries: static/img/gallery holds no other file", ", ".join(f.name for f in unused))
    over = [f"{name} {d:.1f}" for d, name in worst.values() if d > G.SAME_PICTURE]
    check(not over and len(worst) == len(G.FIGURES),
          f"galleries: every file shows the picture embedded in the paper's PDF (mean absolute difference at most "
          f"{G.SAME_PICTURE:g} of 255 allowed); largest per figure: "
          + ", ".join(f"{FIG_NO[k]} {worst[k][0]:.1f}" for k in G.FIGURES if k in worst), ", ".join(over))
    over = [f"{name} {d:.1f}" for d, name in shown.values() if d > SHOWN]
    check(not over, f"galleries: the rendered page shows each tile's picture inside its rect (difference where "
                    f"nothing is drawn over the picture, at most {SHOWN:g} allowed); largest per figure: "
          + ", ".join(f"{FIG_NO[k]} {shown[k][0]:.1f}" for k in G.FIGURES if k in shown), ", ".join(over))
    report("note", "galleries, long side in px (embedded in the PDF -> full file): " + "; ".join(
        f"{FIG_NO[k]} {min(s[0] for s in v)}-{max(s[0] for s in v)} -> {min(s[1] for s in v)}-{max(s[1] for s in v)}"
        for k, v in sizes.items()))
    report("note", f"galleries: {len(lowres)} of {len(entries)} tiles are lowres (no original picture; their files "
                   "hold the picture embedded in the PDF)" + (": " + ", ".join(lowres) if lowres else ""))
    for fig in {id(f): f for _, _, f, _ in tiles}.values():
        for tile, box in fig.stray_boxes:
            report("note", f"fig/{fig.name}.pdf: a red box reaches beyond its tile {tile.id} ({box}); it is cut at "
                           "the tile's edge")


def main() -> None:
    text = B.OUT_JS.read_text()
    P = json.loads(text[text.index("{"):text.rindex("}") + 1])
    paper = B.Paper(B.source_dir("IMAGO_PAPER", "the paper's LaTeX repository (sections/*.tex, fig/*.pdf)"))
    cross = B.source("cross_model", ["models", "judge", "rewards", "probscore"])
    print(f"paper-data.js: built {P['meta']['built']} from paper commit {P['meta']['paperCommit']}; "
          f"the paper is now at {paper.commit}")
    fresh = json.loads(json.dumps(B.build(paper, write_images=False)))
    stale = [k for k in fresh if k != "meta" and fresh[k] != P.get(k)] + [k for k in P if k not in fresh]
    check(not stale, "paper-data.js is what scripts/build.py produces now from the paper and the snapshots",
          "differing keys: " + ", ".join(stale))

    main_table(P, paper)
    table_against_figure_data(P, cross)
    evaluation(P, paper, cross)
    reward(P, paper, cross)
    corpus(P, paper)
    sampling(P, paper)
    teaser(P)
    images(P)
    gallery(P, paper)
    print(f"{counts['ok']} checks passed, {counts['FAIL']} failed, {counts['note']} notes")
    sys.exit(1 if counts["FAIL"] else 0)


if __name__ == "__main__":
    main()
