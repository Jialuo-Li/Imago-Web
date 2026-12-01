#!/usr/bin/env python3
"""Build the data and image assets of the Imago project page from the paper itself.

    python scripts/build.py              # data + images
    python scripts/build.py --no-images  # data only
    python scripts/build.py --refresh-hf # recount benchmark prompts

Every number on the page comes from one of three read-only sources, so re-running this script after the
paper changes keeps the page in sync:

  * PAPER/sections/*.tex      the LaTeX tables (Tab. 1-5), parsed cell by cell;
  * FIGSRC/*/plot_*.py        the scripts that drew the paper's figures; their own loaders and constants are
                              imported, so each chart is drawn from exactly the values the paper plots;
  * PAPER/fig/*.pdf           the image figures: embedded images, prompt text (with its highlight colours),
                              the red callout boxes that are visible, and the appeal mosaics' layout.

PAPER and FIGSRC are the directories named by IMAGO_PAPER and IMAGO_FIGSRC, set in the environment or in a
`.env.local` file (KEY=VALUE lines, not committed) at the repository root.

Output: static/data/paper-data.js (window.PAPER) and static/img/**.webp.
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import os
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402
from matplotlib import cbook  # noqa: E402
from PIL import Image  # noqa: E402
from scipy.stats import gaussian_kde, pearsonr  # noqa: E402
from sklearn.decomposition import PCA  # noqa: E402

WEB = Path(__file__).resolve().parent.parent


def source_dir(key: str, what: str) -> Path:
    """A source directory, from the environment or from KEY=VALUE lines in .env.local at the repository root."""
    value = os.environ.get(key)
    local = WEB / ".env.local"
    if not value and local.is_file():
        for line in local.read_text().splitlines():
            name, sep, rest = line.strip().partition("=")
            if sep and name.strip() == key:
                value = rest.strip().strip("\"'")
    if not value:
        sys.exit(f"{key} is not set: point it at {what} (environment variable, or a line in .env.local)")
    return Path(value).expanduser()


PAPER = FIGSRC = Path()  # set in main()
CACHE = Path(__file__).resolve().parent / "cache"
OUT_JS = WEB / "static" / "data" / "paper-data.js"
IMG = WEB / "static" / "img"

# Benchmarks in the paper's order (increasing mean prompt length) and their regimes (Sec. 3.1).
BENCH = [
    ("t2icompbench", "T2I-CompBench", "short"),
    ("tiifbench", "TIIF-Bench", "short"),
    ("spatialgeneval", "SpatialGenEval", "short"),
    ("t2icorebench_composition", "T2I-CoReBench", "medium"),
    ("lpdbench", "LPD-Bench", "medium"),
    ("arenat2ihard", "Arena-T2I-Hard", "long"),
    ("longbencht2i", "LongBench-T2I", "long"),
]
BENCH_KEYS = [b[0] for b in BENCH]

# The 19 evaluated models as named in the analysis exports -> as named in the paper's tables.
MODEL_NAME = {
    "FLUX.2-klein-4B": "FLUX.2-Klein-4B",
    "FLUX.2-klein-9B": "FLUX.2-Klein-9B",
    "FLUX.2-klein-4B-Base": "FLUX.2-Klein-Base-4B",
    "FLUX.2-klein-9B-Base": "FLUX.2-Klein-Base-9B",
}


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def r4(x) -> float | None:
    if x is None:
        return None
    x = float(x)
    return None if np.isnan(x) else round(x, 4)


# ----------------------------------------------------------------------------------------------- LaTeX tables
def _split_top(s: str, sep: str) -> list[str]:
    """Split on `sep` at brace depth 0 (keeps \\makecell{A\\\\B} intact)."""
    out, depth, cur, i = [], 0, [], 0
    while i < len(s):
        c = s[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        if depth == 0 and s.startswith(sep, i):
            out.append("".join(cur))
            cur, i = [], i + len(sep)
            continue
        cur.append(c)
        i += 1
    out.append("".join(cur))
    return out


def _arg(s: str, start: int) -> tuple[str, int]:
    """The brace group starting at s[start] == '{'; returns (content, index after it)."""
    assert s[start] == "{", s[start:start + 20]
    depth = 0
    for j in range(start, len(s)):
        depth += s[j] == "{"
        depth -= s[j] == "}"
        if depth == 0:
            return s[start + 1:j], j + 1
    raise ValueError("unbalanced braces")


def _strip_cmd(s: str, cmd: str, keep: int | None, nargs: int, opt: bool = False) -> str:
    """Remove every \\cmd[opt]{a1}..{an}; keep argument `keep` (0-based) or nothing."""
    pat = "\\" + cmd
    while True:
        i = s.find(pat)
        if i < 0:
            return s
        j = i + len(pat)
        if j < len(s) and s[j].isalpha():  # a longer command name, e.g. \rule vs \rulefill
            k = s.find(pat, j)
            if k < 0:
                return s
            s = s[:i] + "\x00" + s[i + 1:]  # protect and continue
            continue
        if opt and j < len(s) and s[j] == "[":
            j = s.index("]", j) + 1
        args = []
        for _ in range(nargs):
            while s[j] == " ":
                j += 1
            a, j = _arg(s, j)
            args.append(a)
        s = s[:i] + (args[keep] if keep is not None else "") + s[j:]


def _clean_cell(c: str) -> tuple[str, bool]:
    bold = "\\textbf" in c
    for cmd, keep, n, opt in [("rowcolor", None, 1, False), ("cellcolor", None, 1, False), ("rule", None, 2, True),
                              ("specialrule", None, 3, False), ("textbf", 0, 1, False), ("emph", 0, 1, False),
                              ("textit", 0, 1, False), ("rotatebox", 1, 2, False), ("makecell", 0, 1, False)]:
        c = _strip_cmd(c, cmd, keep, n, opt)
    c = c.replace("\x00", "\\")
    c = re.sub(r"\\(toprule|midrule|bottomrule|hline|footnotesize|small|centering)\b", "", c)
    c = c.replace("\\\\", " ").replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", c).strip(), bold


def tex_table(tex: str, label: str) -> list[dict]:
    """Rows of the tabular after \\label{label}: {"group": name} for \\multicolumn group rows, else
    {"cells": [...], "bold": [...]}."""
    i = tex.index(f"\\label{{{label}}}")
    b = tex.index("\\begin{tabular}", i) + len("\\begin{tabular}")
    while tex[b].isspace():
        b += 1
    _, b = _arg(tex, b)  # skip the column spec, which nests braces
    e = tex.index("\\end{tabular}", b)
    body = re.sub(r"(?m)%.*$", "", tex[b:e])
    rows = []
    for raw in _split_top(body, "\\\\"):
        raw = raw.strip()
        if not raw:
            continue
        if "\\multicolumn" in raw:
            m = re.search(r"\\textit\{([^}]*)\}", raw)
            if m:
                rows.append({"group": m.group(1)})
            continue
        cells = [_clean_cell(c) for c in _split_top(raw, "&")]
        if len(cells) < 2:
            continue
        rows.append({"cells": [c for c, _ in cells], "bold": [bo for _, bo in cells]})
    return rows


def num(s: str):
    s = s.strip()
    if s in ("--", "-", "—", ""):
        return None
    return float(s)


def parse_tables() -> dict:
    reward = (PAPER / "sections" / "reward.tex").read_text()
    dataset = (PAPER / "sections" / "dataset.tex").read_text()

    # Tab. 1: RL with each candidate reward (7 benchmarks), merged with Tab. 4 (PickScore on DrawBench).
    t1, group = {}, None
    for row in tex_table(reward, "tab:reward_composition"):
        if "group" in row:
            group = row["group"]
            t1[group] = []
            continue
        if row["cells"][0].lower().startswith("reward"):
            continue
        name = row["cells"][0].replace(" (w/o RL)", "")
        t1[group].append({"reward": name, "scores": [num(v) for v in row["cells"][1:8]]})
    t4 = {}
    for row in tex_table(reward, "tab:reward_wrap"):
        name = row["cells"][0].replace("+", "").strip()
        if name.lower().startswith("reward"):
            continue
        t4["Base" if name in ("Baseline", "Base (w/o RL)") else name] = [num(v) for v in row["cells"][1:3]]
    for k, (base, rows) in enumerate(t1.items()):
        for r in rows:
            r["pick"] = t4.get(r["reward"], [None, None])[k]

    # Tab. 3: benchmark correlation across PromptScore backbones.
    t3 = []
    for row in tex_table(reward, "tab:reward_backbone_correlation"):
        if row["cells"][0] == "Backbone":
            continue
        t3.append({"backbone": row["cells"][0], "mean": num(row["cells"][1]),
                   "r": [num(v) for v in row["cells"][2:9]]})

    # Tab. 2: Imago-Short vs. Imago-Long.
    t2, group = {}, None
    for row in tex_table(dataset, "tab:prompt_length"):
        if "group" in row:
            group = row["group"]
            t2[group] = []
            continue
        if row["cells"][0].startswith("Training"):
            continue
        t2[group].append({"corpus": row["cells"][0], "scores": [num(v) for v in row["cells"][1:8]]})

    return {"tab1": t1, "tab2": t2, "tab3": t3}


def main_table() -> list[dict]:
    """Tab. 5 (paper): comparison with competitive models, as drawn by the page's Imago section (tables.js mainTable,
    the teaser in charts.js), which shows five compositional benchmarks and PickScore."""
    method = (PAPER / "sections" / "method.tex").read_text()
    rows = tex_table(method, "tab:main_results")
    head = next(r["cells"] for r in rows if "cells" in r and r["cells"][0] == "Model")
    if len(head) != 8:  # Model, Size, five benchmarks, PickScore
        raise SystemExit(f"tab:main_results now has {len(head) - 3} benchmarks, but the page's Imago section is built "
                         "for five. Update that section first, or rebuild the others with "
                         "--only evaluation,reward,corpus.")
    t5, group, sub = [], None, 0
    for row in rows:
        if "group" in row:
            group, sub = row["group"], 0
            continue
        c = row["cells"]
        if c[0] in ("", "Model") or c[1] in ("Size",):
            continue
        size = None if c[1] in ("--", "-") else float(c[1].rstrip("B"))
        if group == "Diffusion / Flow Matching" and c[0] in ("FLUX.2-Klein", "FLUX.2-Klein-Base") and size == 4:
            group = "4B"
        if c[0] in ("Z-Image-Turbo",):
            group = "6B"
        t5.append({"model": c[0], "size": size, "group": group,
                   "scores": [num(v) for v in c[2:7]], "pick": num(c[7])})
    # the two \midrule-separated families have no \multicolumn header: name them by size
    for r in t5:
        if r["group"] == "4B":
            r["group"] = "4B models"
        elif r["group"] == "6B":
            r["group"] = "6B models"
    return t5


# ------------------------------------------------------------------------------------- figure data (paper code)
def benchmark_overview(refresh_hf: bool) -> list[dict]:
    bo = load_module(FIGSRC / "benchmark" / "plot_benchmark_overview.py", "paper_bo")
    judge = bo.parse_alignment(bo.SRC)
    cache = CACHE / "benchmark_prompt_stats.json"
    if refresh_hf or not cache.exists():
        stats = bo.benchmark_prompt_stats()
        CACHE.mkdir(exist_ok=True)
        cache.write_text(json.dumps(stats, indent=1))
    stats = json.loads(cache.read_text())
    out = []
    for key, name, regime in BENCH:
        meta = bo.BENCHMARKS[key]
        scores = judge[key]
        out.append({"key": key, "name": name, "regime": regime,
                    "words": round(stats[key]["avg_words"], 1), "prompts": int(stats[key]["count"]),
                    "score": r4(np.mean(list(scores.values())) / meta["score_max"]), "models": len(scores)})

    # the trend arrow of the paper's figure (plot_benchmark_overview.py, end of main): a quadratic fit of score on
    # log prompt length without LPD-Bench, flat up to its vertex, non-increasing, raised by 0.10
    xs = [stats[k]["avg_words"] for k, _, _ in BENCH if k != "lpdbench"]
    ys = [np.mean(list(judge[k].values())) / bo.BENCHMARKS[k]["score_max"] for k, _, _ in BENCH if k != "lpdbench"]
    coef = np.polyfit(np.log10(xs), ys, 2)
    lx = np.linspace(np.log10(6.5), np.log10(900.0), 240)
    vertex = -coef[1] / (2 * coef[0]) if coef[0] < 0 else lx[0]
    ly = np.minimum.accumulate(np.polyval(coef, np.maximum(lx, vertex))) + 0.10
    trend = [[round(float(10 ** a), 3), round(float(b), 5)] for a, b in zip(lx[::3], ly[::3])]
    if trend[-1][0] < 899:
        trend.append([900.0, round(float(ly[-1]), 5)])
    return out, trend


def pref_evaluators() -> dict:
    ra = load_module(FIGSRC / "alignment" / "plot_reward_alignment.py", "paper_ra")
    df = ra.build_long_df(ra.parse_sections(ra.SRC)).dropna(subset=ra.REWARDS).reset_index(drop=True)
    coords = PCA(n_components=2).fit_transform(df[ra.REWARDS].to_numpy())

    # the panel frame of plot_pairgrid: union of every reward's 50%-mass region, padded
    full_x = (coords[:, 0].min() - 1.0, coords[:, 0].max() + 1.0)
    full_y = (coords[:, 1].min() - 1.0, coords[:, 1].max() + 1.0)
    gx, gy = np.meshgrid(np.linspace(*full_x, 220), np.linspace(*full_y, 220))
    pts = np.vstack([gx.ravel(), gy.ravel()])
    rx, ry = [], []
    for r in ra.REWARDS:
        w = np.clip(df[r].to_numpy(), 0, None)
        z = gaussian_kde(coords.T, weights=w, bw_method=0.45)(pts).reshape(gx.shape)
        flat = np.sort(z.ravel())[::-1]
        lvl = flat[min(np.searchsorted(np.cumsum(flat) / flat.sum(), 0.5), len(flat) - 1)]
        rx.extend(gx[z >= lvl].tolist())
        ry.extend(gy[z >= lvl].tolist())
    xr, yr = max(rx) - min(rx), max(ry) - min(ry)
    xlim = (min(rx) - 0.14 * xr, max(rx) + 0.14 * xr)
    ylim = (min(ry) - 0.20 * yr, max(ry) + 0.20 * yr)

    # each reward's region exactly as _kde_region draws it (grid 180, bw 0.45, 50% mass)
    regions = {}
    X, Y = np.meshgrid(np.linspace(*xlim, 180), np.linspace(*ylim, 180))
    grid = np.vstack([X.ravel(), Y.ravel()])
    for r in ra.REWARDS:
        w = np.clip(df[r].to_numpy(), 0, None)
        Z = gaussian_kde(coords.T, weights=w, bw_method=0.45)(grid).reshape(X.shape)
        flat = np.sort(Z.ravel())[::-1]
        cum = np.cumsum(flat)
        cum /= cum[-1]
        level = flat[min(np.searchsorted(cum, 0.5), len(flat) - 1)]
        fig, ax = plt.subplots()
        cs = ax.contour(X, Y, Z, levels=[level])
        polys = []
        for seg in cs.allsegs[0]:
            if len(seg) < 8:
                continue
            seg = seg[:: max(1, len(seg) // 90)]
            polys.append([[round((x - xlim[0]) / (xlim[1] - xlim[0]), 4),
                           round((y - ylim[0]) / (ylim[1] - ylim[0]), 4)] for x, y in seg])
        plt.close(fig)
        regions[r] = polys

    corr = {a: {b: r4(pearsonr(df[a], df[b])[0]) for b in ra.REWARDS} for a in ra.REWARDS}
    rbar = {a: r4(np.mean([pearsonr(df[a], df[b])[0] for b in ra.REWARDS if b != a])) for a in ra.REWARDS}
    return {"order": [ra.DISPLAY[r] for r in ra.REWARDS],
            "edge": {ra.DISPLAY[r]: ra.EDGE_COLORS[r] for r in ra.REWARDS},
            "fill": {ra.DISPLAY[r]: ra.FILL_COLORS[r] for r in ra.REWARDS},
            "regions": {ra.DISPLAY[r]: regions[r] for r in ra.REWARDS},
            "r": {ra.DISPLAY[a]: {ra.DISPLAY[b]: corr[a][b] for b in ra.REWARDS} for a in ra.REWARDS},
            "rbar": {ra.DISPLAY[a]: rbar[a] for a in ra.REWARDS},
            "cells": int(len(df))}


def reward_alignment() -> dict:
    ac = load_module(FIGSRC / "alignment" / "plot_alignment_correlation.py", "paper_ac")
    sections = ac.parse_sections(ac.SRC)
    labels = {
        "CLIPScore": "CLIPScore", "HPSv3": "HPSv3", "PickScore": "PickScore", "ImageReward": "ImageReward",
        "UnifiedReward-9B": "UnifiedReward", "VQAScore-9B": "ProbScore",
        "VQAScore-Gemma-4-E4B": "Gemma-4-E4B-it", "VQAScore-GLM-5.3-Flash": "GLM-5.3-Flash",
    }
    groups = {}
    for gkey, cols in ac.GROUPS.items():
        series = []
        for col in cols:
            name = labels[col]
            if gkey == "rewards_vqa" and col == "VQAScore-9B":
                name = "Qwen3.5-9B"
            per_bench = []
            for bench in ac.BENCHMARKS:
                df = sections[bench]
                judge = df[ac.JUDGE_COL].values
                y = ac.minmax(judge)
                vals = df[col].values
                mask = ~(np.isnan(vals) | np.isnan(judge))
                xr, yp, models = vals[mask], y[mask], [MODEL_NAME.get(m, m) for m in df.index[mask]]
                const = (xr.max() - xr.min()) == 0
                x = np.zeros_like(xr, dtype=float) if const else (xr - xr.min()) / (xr.max() - xr.min())
                if const:
                    fit, r = {"flat": r4(np.nanmean(yp))}, None
                else:
                    slope, icpt = np.polyfit(x, yp, 1)
                    fit, r = {"slope": r4(slope), "intercept": r4(icpt)}, r4(pearsonr(xr, judge[mask])[0])
                per_bench.append({"r": r, "fit": fit,
                                  "pts": [[m, r4(a), r4(b)] for m, a, b in zip(models, x, yp)]})
            series.append({"key": col, "name": name, "color": ac.COLORS[col], "bench": per_bench,
                           "highlight": col == ac.HIGHLIGHT})
        groups["classic" if gkey == "rewards_classic" else "variants"] = series
    return groups


def spectra() -> dict:
    sp = load_module(FIGSRC / "reward_ablation" / "plot_promptscore_spectra.py", "paper_sp")
    return {"regimes": [n for n, _ in sp.REGIMES],
            "models": {m: {r: [r4(v) for v in sp.regime_gains(m, r)] for r in sp.REWARDS} for m in sp.DATA}}


def scaling(tab3: list[dict]) -> dict:
    vb = load_module(FIGSRC / "reward_ablation" / "plot_vqa_size_box.py", "paper_vb")
    d1, d2 = vb.load_summary(vb.SRC, "Table 1.Summary"), vb.load_summary(vb.SRC, "Table 2.Summary")
    backbones = ["Base (w/o RL)", "Qwen3.5-4B", "Qwen3.5-9B", "Qwen3.5-27B", "Gemma-4-31B", "GLM-5.3-Flash"]
    mean_r = {row["backbone"]: row["mean"] for row in tab3}
    panels = []
    for label, prefix in vb.BASES:
        scheme = vb.CONFIG["panel_colors"][prefix]
        boxes = []
        for i, v in enumerate(vb.VARIANTS):
            src = d1 if v == "Base" else d2
            row = f"{prefix}-{v}"
            vals = [vb.normalise(float(src.loc[row, b]), b) for b in vb.BENCHMARKS]
            st = cbook.boxplot_stats(np.array(vals), whis=(0, 100))[0]
            boxes.append({"label": vb.CONFIG["x_labels"][i], "backbone": backbones[i],
                          "meanR": mean_r.get(backbones[i]), "color": scheme["box_colors"][i],
                          "min": r4(st["whislo"]), "q1": r4(st["q1"]), "med": r4(st["med"]),
                          "q3": r4(st["q3"]), "max": r4(st["whishi"]),
                          "values": {b.replace("-Composition", ""): r4(x) for b, x in zip(vb.BENCHMARKS, vals)}})
        panels.append({"model": scheme["label"], "boxes": boxes})
    return {"panels": panels}


def prompt_designs() -> dict:
    ps = load_module(FIGSRC / "prompt_ablation" / "plot_summary.py", "paper_ps")
    df, base_df = ps.load_part1_summary(ps.SRC), ps.load_part2_base(ps.SRC)
    out = {}
    for label, prefix in ps.BASES:
        base = np.array([base_df.loc[f"{prefix}-Base", b] for b in ps.BENCHMARKS], dtype=float)
        series = []
        for v in ps.VARIANTS:
            raw = np.array([df.loc[f"{prefix}-{v}", b] for b in ps.BENCHMARKS], dtype=float)
            gains = (raw - base) / base * 100.0
            series.append({"key": v, "name": ps.LEGEND_LABELS[v], "color": ps.COLORS[v],
                           "gain": [r4(g) for g in gains], "mean": r4(np.mean(gains)), "highlight": v == ps.HIGHLIGHT})
        out["FLUX.2-Klein-Base-4B" if prefix.startswith("FLUX") else "Z-Image"] = series
    return out


def schedules() -> dict:
    rg = load_module(FIGSRC / "prompt_ablation" / "plot_relative_gain.py", "paper_rg")
    names = {"Imago-Short": "Imago-Short", "Imago-Long": "Imago-Long",
             rg.JOINT_LABEL: "Joint (Imago-Short ∪ Long)", rg.SEQUENTIAL_LABEL: "Sequential (Imago-Short → Long)"}
    keys = {"Imago-Short": "short", "Imago-Long": "long", rg.JOINT_LABEL: "joint", rg.SEQUENTIAL_LABEL: "seq"}
    out = {"words": rg.PROMPT_LEN, "models": {}}
    for model, rows in rg.DATA.items():
        base = rows["Base"]
        out["models"]["FLUX.2-Klein-Base-4B" if model.startswith("FLUX") else model] = [
            {"key": keys[s], "name": names[s], "color": rg.STRATEGY_STYLE[s]["color"],
             "dashed": rg.STRATEGY_STYLE[s]["ls"] == "--", "gain": [r4(g) for g in rg.relative_gain(v, base)]}
            for s, v in rows.items() if s != "Base"]
    return out


# ------------------------------------------------------------------------------------------- image figures
def _save_xref(doc, xref: int, out: Path, quality: int = 90) -> tuple[int, int]:
    pix = pymupdf.Pixmap(doc, xref)
    if pix.n - pix.alpha > 3 or pix.alpha:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix) if pix.n - pix.alpha > 3 else pymupdf.Pixmap(pix, 0)
    img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "WEBP", quality=quality, method=6)
    return img.size


def _segments(lines: list[list[tuple[str, str]]]) -> list[dict]:
    """Spans [(text, kind)] per line -> merged segments [{t, k}] with highlight whitespace and trailing
    punctuation moved outside the highlight, and same-kind highlights joined across spaces/line breaks."""
    raw = []
    for li, spans in enumerate(lines):
        if li:
            raw.append((" ", ""))
        for text, kind in spans:
            if kind and text.strip():
                lead = text[: len(text) - len(text.lstrip())]
                core = text.strip()
                trail = text[len(text.rstrip()):]
                m = re.match(r"^(.*?)([.,;:]*)$", core)
                core, punct = m.group(1), m.group(2)
                raw += [(lead, ""), (core, kind), (punct + trail, "")]
            else:
                raw.append((text, ""))
    segs: list[list] = []
    for text, kind in raw:
        if not text:
            continue
        if segs and segs[-1][1] == kind:
            segs[-1][0] += text
        elif (kind and len(segs) >= 2 and segs[-1][1] == "" and re.fullmatch(r"[,;]?\s*", segs[-1][0])
              and segs[-2][1] == kind):
            # one highlighted phrase broken by a line end (and possibly a comma) in the figure
            gap = segs.pop()[0]
            segs[-1][0] += (gap.strip() + " ") + text
        else:
            segs.append([text, kind])
    out = []
    for text, kind in segs:
        text = re.sub(r"\s+", " ", text)
        out.append({"t": text, "k": kind} if kind else {"t": text})
    if out:
        out[0]["t"] = out[0]["t"].lstrip()
        out[-1]["t"] = out[-1]["t"].rstrip()
    return out


def _lines_in(page, rect: pymupdf.Rect, color_kind: dict[int, str]) -> list[list[tuple[str, str]]]:
    lines = []
    for b in page.get_text("dict")["blocks"]:
        if b.get("type") != 0:
            continue
        for ln in b["lines"]:
            if not rect.contains(pymupdf.Rect(ln["bbox"]).tl):
                continue
            lines.append((ln["bbox"][1], ln["bbox"][0],
                          [(s["text"], color_kind.get(s["color"], "")) for s in ln["spans"]]))
    lines.sort(key=lambda t: (round(t[0]), t[1]))
    return [spans for _, _, spans in lines if "".join(t for t, _ in spans).strip()]


def reward_hacking(write_images: bool) -> list[dict]:
    """Fig. 5 (paper): reward hacking, 2 rows x 5 rewards."""
    doc = pymupdf.open(PAPER / "fig" / "reward_visual.pdf")
    page = doc[0]
    cols = ["Base model", "CLIPScore", "HPSv3", "UnifiedReward", "ProbScore"]
    keys = ["base", "clipscore", "hpsv3", "unifiedreward", "probscore"]
    rows = []
    for model, slug, xrefs, ty in [("FLUX.2-Klein-Base-4B", "flux4b_fox", [7, 8, 9, 10, 11], 300),
                                   ("Z-Image", "zimage_cyberpunk", [18, 19, 20, 21, 22], 600)]:
        prompt = " ".join(" ".join(s for s, _ in ln) for ln in _lines_in(page, pymupdf.Rect(150, ty, 1330, ty + 40), {}))
        items = []
        for k, label, xr in zip(keys, cols, xrefs):
            path = f"static/img/reward/{slug}_{k}.webp"
            if write_images:
                _save_xref(doc, xr, WEB / path)
            items.append({"reward": label, "img": path})
        rows.append({"model": model, "prompt": re.sub(r"\s+", " ", prompt).strip(), "items": items})
    return rows


def prompt_design_examples(write_images: bool) -> list[dict]:
    """Fig. 8 (paper): one seed prompt expanded into four designs (text colours = scene-graph primitives)."""
    doc = pymupdf.open(PAPER / "fig" / "prompt_type_example.pdf")
    page = doc[0]
    kinds = {0x007DE3: "entity", 0x009605: "attribute", 0xBF8F00: "relation"}
    designs = [  # (key, name, text region, embedded image xref)
        ("seed", "Seed prompt", (700, 360, 1010, 470), 24),
        ("balanced", "Balanced", (1000, 320, 1480, 470), 49),
        ("entity", "Entity-centric", (240, 15, 710, 170), 38),
        ("attribute", "Attribute-centric", (240, 320, 710, 470), 55),
        ("relation", "Relation-centric", (1000, 15, 1480, 170), 61),
    ]
    res = []
    for key, name, trect, xref in designs:
        segs = _segments(_lines_in(page, pymupdf.Rect(*trect), kinds))
        path = f"static/img/corpus/{key}.webp"
        if write_images:
            _save_xref(doc, xref, WEB / path)
        res.append({"key": key, "name": name, "segments": segs, "img": path})
    return res


def compositional_examples(write_images: bool) -> list[dict]:
    """Fig. 11 (paper): compositional fidelity, prompts with red highlights and the visible red boxes."""
    doc = pymupdf.open(PAPER / "fig" / "imago_example.pdf")
    page = doc[0]
    xpos = {im["xref"]: pymupdf.Rect(im["bbox"]) for im in page.get_image_info(xrefs=True)}
    red = []
    for d in page.get_drawings():
        c, rc = d.get("color"), d["rect"]
        if c and c[0] > 0.85 and c[1] < 0.3 and c[2] < 0.3 and rc.width > 5 and rc.height > 5:
            red.append((rc, d.get("width") or 2.0))

    def visible(rc: pymupdf.Rect) -> bool:
        x, y = (rc.x0 + rc.x1) / 2, rc.y0
        pix = page.get_pixmap(clip=pymupdf.Rect(x - 3, y - 3, x + 3, y + 3), dpi=144, alpha=False)
        a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)[..., :3].astype(int)
        return ((a[..., 0] > 180) & (a[..., 1] < 90) & (a[..., 2] < 90)).mean() > 0.1

    def boxes(xr: int) -> list[dict]:
        host = xpos[xr]
        res = []
        for rc, lw in red:
            cx, cy = (rc.x0 + rc.x1) / 2, (rc.y0 + rc.y1) / 2
            if host.contains(pymupdf.Point(cx, cy)) and visible(rc):
                res.append({"x": round((rc.x0 - host.x0) / host.width * 100, 2),
                            "y": round((rc.y0 - host.y0) / host.height * 100, 2),
                            "w": round(rc.width / host.width * 100, 2),
                            "h": round(rc.height / host.height * 100, 2), "thin": lw < 3})
        return res

    comp = []
    for model, ours, base_name, x0, x1, rows_ in [
        ("4b", "Imago-4B", "FLUX.2-Klein-Base-4B", 30, 370, [("short", 43, 52), ("medium", 40, 49), ("long", 37, 46)]),
        ("6b", "Imago-6B", "Z-Image", 980, 1320, [("short", 22, 34), ("medium", 19, 31), ("long", 16, 28)]),
    ]:
        for regime, bxr, ixr in rows_:
            y0 = xpos[bxr].y0
            src_lines = _lines_in(page, pymupdf.Rect(x0, y0 - 5, x1, y0 + 30), {})
            source = "".join(t for t, _ in src_lines[0]).replace("Source:", "").strip() if src_lines else ""
            lines = _lines_in(page, pymupdf.Rect(x0, y0 + 30, x1, y0 + 270), {0xEE220C: "hl"})
            slug = f"{'flux4b' if model == '4b' else 'zimage'}_{regime}"
            bpath, ipath = f"static/img/comp/{slug}_base.webp", f"static/img/comp/{slug}_imago.webp"
            if write_images:
                _save_xref(doc, bxr, WEB / bpath)
                _save_xref(doc, ixr, WEB / ipath)
            comp.append({"model": model, "regime": regime, "source": source, "baseName": base_name,
                         "oursName": ours, "segments": _segments(lines), "base": bpath, "ours": ipath,
                         "baseBoxes": boxes(bxr), "oursBoxes": boxes(ixr)})
    return comp


def appeal_mosaics(write_images: bool) -> dict:
    """Figs. 12-13 (paper): visual appeal mosaics, laid out as in the paper."""
    appeal = {}
    for tag, pdf, base_name, ours in [("4b", "imago_4b_appeal.pdf", "FLUX.2-Klein-Base-4B", "Imago-4B"),
                                      ("6b", "imago_6b_appeal.pdf", "Z-Image", "Imago-6B")]:
        doc = pymupdf.open(PAPER / "fig" / pdf)
        page = doc[0]
        W, H = page.rect.width, page.rect.height
        labels = []
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") == 0:
                for ln in b["lines"]:
                    labels.append(("".join(s["text"] for s in ln["spans"]).strip(), pymupdf.Rect(ln["bbox"])))
        tiles = []
        for im in page.get_image_info(xrefs=True):
            rc = pymupdf.Rect(im["bbox"])
            lab = next((t for t, lr in labels if (rc & lr).get_area() > 0.5 * lr.get_area()), "")
            side = "ours" if lab.startswith("Imago") else "base"
            path = f"static/img/appeal{tag}/{im['xref']}_{side}.webp"
            if write_images:
                _save_xref(doc, im["xref"], WEB / path)
            tiles.append({"img": path, "side": side, "x": round(rc.x0 / W * 100, 3), "y": round(rc.y0 / H * 100, 3),
                          "w": round(rc.width / W * 100, 3), "h": round(rc.height / H * 100, 3)})
        # pair each base tile with its Imago tile: the nearest Imago tile of the same shape
        bases = [t for t in tiles if t["side"] == "base"]
        ours_t = [t for t in tiles if t["side"] == "ours"]
        for i, bt in enumerate(sorted(bases, key=lambda t: (t["x"], t["y"]))):
            cand = [o for o in ours_t if abs(o["w"] - bt["w"]) < 1 and abs(o["h"] - bt["h"]) < 1 and "pair" not in o]
            o = min(cand, key=lambda o: abs(o["x"] - bt["x"]) + abs(o["y"] - bt["y"]))
            bt["pair"] = o["pair"] = i
        appeal[tag] = {"aspect": round(W / H, 4), "baseName": base_name, "oursName": ours,
                       "tiles": sorted(tiles, key=lambda t: (t["pair"], t["side"] != "base"))}
    return appeal


# ------------------------------------------------------------------------------------------------------- main
# The page's sections and the data each one draws ("qual.<name>": an image figure). --only rebuilds some sections and
# keeps the others' data as they are in paper-data.js, e.g. while a section of the paper is still being rewritten.
SECTIONS = {
    "evaluation": ["benchmarks", "benchTrend", "prefEval"],
    "reward": ["rewardAlign", "rewardRL", "spectra", "scaling", "backboneCorr", "qual.rewardHacking"],
    "corpus": ["promptLength", "designs", "schedules", "qual.designs"],
    "imago": ["main", "qual.compositional", "qual.appeal"],
}
IMAGE_FIGURES = {"rewardHacking": reward_hacking, "designs": prompt_design_examples,
                 "compositional": compositional_examples, "appeal": appeal_mosaics}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--refresh-hf", action="store_true", help="recount benchmark prompts from Hugging Face")
    ap.add_argument("--only", metavar="SECTIONS", help="comma-separated sections to rebuild "
                    f"({', '.join(SECTIONS)}); the others keep their current data")
    args = ap.parse_args()
    global PAPER, FIGSRC
    PAPER = source_dir("IMAGO_PAPER", "the paper's LaTeX repository (sections/*.tex, fig/*.pdf)")
    FIGSRC = source_dir("IMAGO_FIGSRC", "the directory of the paper's figure scripts (*/plot_*.py)")
    sections = [x.strip() for x in args.only.split(",") if x.strip()] if args.only else list(SECTIONS)
    if unknown := [x for x in sections if x not in SECTIONS]:
        ap.error(f"unknown section(s) {', '.join(unknown)}; choose from {', '.join(SECTIONS)}")
    keys = [k for x in sections for k in SECTIONS[x]]

    data = {}
    if args.only:
        old = OUT_JS.read_text()
        data = json.loads(old[old.index("{"):old.rindex("}") + 1])
    tables = parse_tables() if {"rewardRL", "scaling", "backboneCorr", "promptLength"} & set(keys) else {}
    producers = {
        "prefEval": pref_evaluators,
        "rewardAlign": reward_alignment,
        "rewardRL": lambda: tables["tab1"],
        "spectra": spectra,
        "scaling": lambda: scaling(tables["tab3"]),
        "backboneCorr": lambda: tables["tab3"],
        "promptLength": lambda: tables["tab2"],
        "designs": prompt_designs,
        "schedules": schedules,
        "main": main_table,
    }
    for k in keys:
        if k == "benchmarks":
            data["benchmarks"], data["benchTrend"] = benchmark_overview(args.refresh_hf)
        elif k.startswith("qual."):
            name = k.split(".", 1)[1]
            data.setdefault("qual", {})[name] = IMAGE_FIGURES[name](not args.no_images)
        elif k in producers:
            data[k] = producers[k]()
    OUT_JS.parent.mkdir(parents=True, exist_ok=True)
    OUT_JS.write_text("/* Generated by scripts/build.py from the paper sources. Do not edit by hand. */\n"
                      "window.PAPER = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"wrote {OUT_JS.relative_to(WEB)} ({OUT_JS.stat().st_size / 1024:.1f} KB): {', '.join(sections)}")


if __name__ == "__main__":
    main()
