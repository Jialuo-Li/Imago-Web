#!/usr/bin/env python3
"""Build the data file and the image assets of the Imago project page from the paper.

    python scripts/build.py              # data + images
    python scripts/build.py --no-images  # data only

Two read-only sources:

  * PAPER                    the paper's LaTeX repository, named by IMAGO_PAPER (an environment variable, or a
                             KEY=VALUE line in .env.local at the repository root, which is not committed). When it
                             is a git checkout its files are read at the committed HEAD, so edits in progress never
                             reach the page.
      sections/**.tex        every table, parsed cell by cell, and the corpus sizes of Sec. 5.1
      fig/*.pdf              the qualitative figures, rendered to WebP; Fig. 9 (text, highlights, images)
  * scripts/sources/*.json   snapshots of the data behind the paper's plots; "_source" in each file says where it
                             comes from and how it was checked against the figure

Output: static/data/paper-data.js (window.PAPER; one function below per key) and static/img/{qual,corpus}/*.webp.
The script stops with a message when a table or a snapshot does not have the shape it expects.
scripts/check_data.py re-derives what can be re-derived from the result and compares it with the paper.
"""
from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

WEB = Path(__file__).resolve().parent.parent
SOURCES = Path(__file__).resolve().parent / "sources"
OUT_JS = WEB / "static" / "data" / "paper-data.js"

# The seven benchmarks in the paper's order (increasing mean prompt length) and the three base models of the studies.
BENCH = [("tcb", "T2I-CompBench"), ("tiif", "TIIF-Bench"), ("sge", "SpatialGenEval"), ("core", "T2I-CoReBench"),
         ("lpd", "LPD-Bench"), ("at2i", "Arena-T2I-Hard"), ("lbt", "LongBench-T2I")]
BENCH_KEYS = [k for k, _ in BENCH]
BENCH_NAMES = [n for _, n in BENCH]
STUDY = {"FLUX.2-Klein-Base-4B": "flux", "Z-Image": "zimage", "SANA-1.5-1.6B": "sana"}


def fail(message: str):
    sys.exit(f"build.py: {message}")


def expect(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


# ------------------------------------------------------------------------------------------------ the paper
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


class Paper:
    """The paper repository. Files come from the committed HEAD when it is a git checkout, else from the directory."""

    def __init__(self, root: Path):
        self.root = root
        expect((root / "sections").is_dir(), f"IMAGO_PAPER has no sections/ directory: {root}")
        done = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
        self.commit = done.stdout.strip() if done.returncode == 0 else None

    def read(self, rel: str) -> bytes:
        if self.commit:
            done = subprocess.run(["git", "-C", str(self.root), "show", f"HEAD:{rel}"], capture_output=True)
            expect(done.returncode == 0, f"the paper has no file {rel} at its HEAD")
            return done.stdout
        expect((self.root / rel).is_file(), f"the paper has no file {rel}")
        return (self.root / rel).read_bytes()

    def text(self, rel: str) -> str:
        return self.read(rel).decode("utf-8")

    def pdf(self, name: str):
        return pymupdf.open(stream=self.read(f"fig/{name}.pdf"), filetype="pdf")


# -------------------------------------------------------------------------------------------- LaTeX tables
# Commands dropped with their arguments {name: number of arguments}, commands replaced by one of their arguments
# {name: (number of arguments, the one kept)}, symbols, and the horizontal rules between rows.
DROP = {"rowcolor": 1, "cellcolor": 1, "citep": 1, "rule": 2}
KEEP = {"textbf": (1, 0), "emph": (1, 0), "textit": (1, 0), "text": (1, 0), "makecell": (1, 0), "rotatebox": (2, 1),
        "multirow": (3, 2), "multicolumn": (3, 2), "textcolor": (2, 1), "textsubscript": (1, 0)}
SYMBOL = {"times": "×", "to": "→", "cup": "∪", "dots": "…", "uparrow": "↑",
          "\\": " ", ",": "", "%": "%", "{": "{", "}": "}"}
SUPERSCRIPT = str.maketrans("0123456789-+", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺")
RULES = re.compile(r"\\(toprule|midrule|bottomrule|hline|specialrule(\{[^}]*\}){3}|cmidrule(\([^)]*\))?\{[^}]*\})")


def _group(s: str, i: int) -> tuple[str, int]:
    """The brace group that starts at s[i]; returns (content, index after it)."""
    expect(s[i] == "{", f"LaTeX: expected '{{' at ...{s[i:i + 30]!r}")
    depth = 0
    for j in range(i, len(s)):
        depth += (s[j] == "{") - (s[j] == "}")
        if depth == 0:
            return s[i + 1:j], j + 1
    fail(f"LaTeX: unbalanced braces in {s[:60]!r}")


def _split(s: str, sep: str) -> list[str]:
    """Split on `sep` outside braces (keeps \\makecell{A\\\\B} whole); escaped characters are skipped."""
    out, depth, start, i = [], 0, 0, 0
    while i < len(s):
        if depth == 0 and s.startswith(sep, i):
            out.append(s[start:i])
            i = start = i + len(sep)
            continue
        if s[i] == "\\":
            i += 2
            continue
        depth += (s[i] == "{") - (s[i] == "}")
        i += 1
    return out + [s[start:]]


def detex(s: str) -> str:
    """Plain text of a table cell: formatting commands removed, math symbols as Unicode, subscripts as ' [..]'.
    An unknown command is an error, so that a cell is never silently misread."""
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c in "{}$":                                           # grouping braces and math delimiters
            i += 1
        elif c == "^":                                           # a superscript, e.g. 10^{-5}
            arg, i = _group(s, i + 1) if s[i + 1] == "{" else (s[i + 1], i + 2)
            out.append(arg.translate(SUPERSCRIPT))
        elif c != "\\":
            out.append(" " if c == "~" else c)
            i += 1
        else:
            m = re.match(r"\\([A-Za-z]+|.)", s[i:], re.S)
            name, i = m.group(1), i + m.end()
            if name in SYMBOL:
                out.append(SYMBOL[name])
                continue
            expect(name in DROP or name in KEEP, f"LaTeX: unknown command \\{name} in table cell {s[:80]!r}")
            while i < len(s) and s[i] in "[(":                  # optional arguments
                i = s.index("]" if s[i] == "[" else ")", i) + 1
            args = []
            for _ in range(DROP.get(name) or KEEP[name][0]):
                while s[i].isspace():
                    i += 1
                arg, i = _group(s, i)
                args.append(arg)
            if name in KEEP:
                inner = detex(args[KEEP[name][1]])
                out.append(f" [{inner}]" if name == "textsubscript" else inner)
    return re.sub(r"\s+", " ", "".join(out).replace("--", "–")).strip()


class Row:
    """One table row: raw cells, whether a horizontal rule precedes it, and its title if it is a group heading."""

    def __init__(self, raw: str, rule: bool):
        self.raw = [c.strip() for c in _split(raw, "&")]
        self.rule = rule
        self.title = detex(self.raw[0]) if len(self.raw) == 1 and "\\multicolumn" in raw else None

    def __len__(self) -> int:
        return len(self.raw)

    def text(self, i: int) -> str:
        return detex(self.raw[i])

    def bold(self, i: int) -> bool:
        return "\\textbf" in self.raw[i]

    def num(self, i: int) -> float | None:
        """The number printed in cell i ('--' is None); a sign, thousands separators and a trailing × are accepted."""
        text = self.text(i).split(" [")[0]
        if text in ("–", "-", ""):
            return None
        m = re.fullmatch(r"([+-]?[\d,]*\.?\d+)\s*×?", text)
        expect(m is not None, f"LaTeX: expected a number, found {text!r}")
        return float(m.group(1).replace(",", ""))

    def nums(self, cols) -> list:
        return [self.num(i) for i in cols]


def tex_table(tex: str, label: str) -> list[Row]:
    """The rows of the tabular that follows \\label{label}."""
    expect(f"\\label{{{label}}}" in tex, f"the paper has no table \\label{{{label}}}")
    start = tex.index("\\begin{tabular}", tex.index(f"\\label{{{label}}}")) + len("\\begin{tabular}")
    while tex[start].isspace():
        start += 1
    _, start = _group(tex, start)                                # the column specification
    body = re.sub(r"(?m)(?<!\\)%.*$", "", tex[start:tex.index("\\end{tabular}", start)])
    rows, rule = [], False
    for raw in _split(body, "\\\\"):
        stripped = RULES.sub("", raw).strip()
        rule = rule or stripped != raw.strip()
        if stripped:
            rows.append(Row(stripped, rule))
            rule = False
    return rows


def squash(s: str) -> str:
    return re.sub(r"[\s\-]", "", s).lower()


def check_header(row: Row, names: list[str], label: str) -> None:
    found = [row.text(i) for i in range(len(row))]
    expect([squash(x) for x in found] == [squash(x) for x in names],
           f"{label}: the header is {found}, expected {names}")


def blocks(rows: list[Row], label: str) -> list[tuple[str | None, list[Row]]]:
    """Data rows by block. A block starts at a group heading, or at a rule that no heading follows."""
    out: list[tuple[str | None, list[Row]]] = []
    for row in rows:
        if row.title is not None:
            out.append((row.title, []))
        else:
            if row.rule or not out:
                out.append((None, []))
            out[-1][1].append(row)
    out = [b for b in out if b[1]]
    expect(bool(out), f"{label}: no data rows")
    return out


def study_table(paper: Paper, rel: str, label: str, header: list[str], names: list[str], models: list[str]) -> dict:
    """A table with one block per base model and the same named rows in each: {model key: {row name: Row}}."""
    rows = tex_table(paper.text(rel), label)
    check_header(rows[0], header, label)
    found = blocks(rows[1:], label)
    expect([t for t, _ in found] == models, f"{label}: blocks are {[t for t, _ in found]}, expected {models}")
    out = {}
    for title, block in found:
        got = [r.text(0) for r in block]
        expect(got == names, f"{label}, {title}: rows are {got}, expected {names}")
        expect(all(len(r) == len(header) for r in block), f"{label}, {title}: a row does not have {len(header)} cells")
        out[STUDY[title]] = dict(zip(names, block))
    return out


SCORES = range(1, 8)       # the seven benchmark columns of the study tables
TWO, THREE = list(STUDY)[:2], list(STUDY)


# ---------------------------------------------------------------------------------------------- snapshots
def source(name: str, keys: list[str]) -> dict:
    path = SOURCES / f"{name}.json"
    expect(path.is_file(), f"missing snapshot scripts/sources/{name}.json")
    data = json.loads(path.read_text())
    missing = [k for k in keys if k not in data]
    expect(not missing, f"scripts/sources/{name}.json has no {missing}")
    return data


def rnd(x, digits: int):
    return None if x is None else round(float(x), digits)


def printed(x, digits: int = 2) -> float:
    """A value as the figure prints it (Python's fixed-point formatting, as in the plotting scripts)."""
    return float(f"{x:.{digits}f}")


def pearson(x, y) -> float:
    return float(np.corrcoef(np.asarray(x, float), np.asarray(y, float))[0, 1])


# ------------------------------------------------------------------------------------- Sec. 3: evaluation
def benchmarks(paper: Paper, cross: dict) -> list[dict]:
    """Tab. 11 (prompts, words, scale, normalization) and the mean normalized score of the evaluated models, the
    height of each bubble in Fig. 4 right."""
    label = "tab:eval_benchmark_summary"
    rows = tex_table(paper.text("sections/appendix/eval_details.tex"), label)
    check_header(rows[0], ["Benchmark", "Prompts", "Mean Words", "Median (Range)", "Native Scale", "Normalization"],
                 label)
    found = blocks(rows[1:], label)
    regimes = [(re.match(r"(\w+)-Prompt Regime", title or ""), block) for title, block in found]
    expect(all(m for m, _ in regimes) and [m.group(1) for m, _ in regimes] == ["Short", "Medium", "Long"],
           f"{label}: the regimes are {[t for t, _ in found]}")
    flat = [(m.group(1).lower(), row) for m, block in regimes for row in block]
    expect(len(flat) == 7, f"{label}: {len(flat)} benchmarks, expected 7")
    out = []
    for (key, name), (regime, row) in zip(BENCH, flat):
        expect(row.text(0).startswith(name), f"{label}: row {row.text(0)!r} where {name} was expected")
        norm = re.fullmatch(r"s / (\d+)", row.text(5))
        expect(norm is not None, f"{label}: normalization {row.text(5)!r} is not of the form s / N")
        norm = int(norm.group(1))
        out.append({"key": key, "name": name, "regime": regime, "prompts": int(row.num(1)), "words": row.num(2),
                    "scale": row.text(4), "norm": norm, "mean": rnd(np.mean(cross["judge"][key]) / norm, 4),
                    "decimals": 3 if norm == 5 else 2})       # of native-scale scores, as in Tabs. 1, 4, 5, 7, 8
    return out


def pref_eval(cross: dict) -> dict:
    """Fig. 4 left: Pearson r between the four preference evaluators over the pooled (benchmark, model) scores, each
    standardized within its benchmark; r-bar is an evaluator's mean r with the other three. Two decimals, as
    printed."""
    names = ["HPSv3", "PickScore", "ImageReward", "UnifiedReward"]
    pooled = {}
    for name in names:
        per_bench = [np.asarray(cross["rewards"][name][b], float) for b in BENCH_KEYS]
        pooled[name] = np.concatenate([(v - v.mean()) / v.std() for v in per_bench])
    r = {(a, b): pearson(pooled[a], pooled[b]) for a in names for b in names if a != b}
    return {"names": names,
            "rbar": {a: printed(np.mean([r[a, b] for b in names if b != a])) for a in names},
            "pair": [{"a": a, "b": b, "r": printed(r[a, b])} for i, a in enumerate(names) for b in names[i + 1:]]}


# ----------------------------------------------------------------------------------------- Sec. 4: reward
def minmax(values) -> np.ndarray:
    v = np.asarray(values, float)
    return (v - v.min()) / (v.max() - v.min())


def reward_align(cross: dict) -> dict:
    """Fig. 5: per benchmark, each model's benchmark score against each reward's mean score, both min-max normalized
    over the models as in the figure; r is the Pearson correlation of the raw values."""
    series = {**{k: cross["rewards"][k] for k in ["CLIPScore", "HPSv3", "PickScore", "ImageReward", "UnifiedReward"]},
              "ProbScore": cross["probscore"]["Qwen3.5-9B"]}
    points = {}
    for b in BENCH_KEYS:
        y = minmax(cross["judge"][b])
        x = {name: minmax(vals[b]) for name, vals in series.items()}
        points[b] = [{"model": model, "y": rnd(y[i], 4), "x": {name: rnd(x[name][i], 4) for name in series}}
                     for i, model in enumerate(cross["models"])]
    r = {name: [rnd(pearson(vals[b], cross["judge"][b]), 3) for b in BENCH_KEYS] for name, vals in series.items()}
    return {"rewards": list(series), "r": r, "points": points}


def families(cross: dict) -> dict:
    """Fig. 6: the same correlation for ProbScore on three MLLM backbones."""
    backbones = ["Qwen3.5-9B", "Gemma-4-E4B-it", "GLM-5.3-Flash"]
    scores, judge = cross["probscore"], cross["judge"]
    return {"backbones": backbones,
            "r": {k: [rnd(pearson(scores[k][b], judge[b]), 3) for b in BENCH_KEYS] for k in backbones}}


def reward_rl(paper: Paper) -> dict:
    """Tab. 1 (seven benchmarks, native scales) and Tab. 2 (PickScore x100 on DrawBench)."""
    rewards = ["Base (w/o RL)", "CLIPScore", "HPSv3", "UnifiedReward", "ProbScore"]
    tab1 = study_table(paper, "sections/reward.tex", "tab:reward_composition", ["Reward"] + BENCH_NAMES, rewards, TWO)
    label = "tab:reward_wrap"
    rows = tex_table(paper.text("sections/reward.tex"), label)
    check_header(rows[0], ["Reward"] + TWO, label)
    pick = {r.text(0).removeprefix("+ "): r for r in rows[1:]}
    expect(list(pick) == rewards, f"{label}: rows are {list(pick)}, expected {rewards}")
    out = {"rewards": rewards}
    for col, model in enumerate(TWO, start=1):
        key = STUDY[model]
        out[key] = {"scores": {name: tab1[key][name].nums(SCORES) for name in rewards},
                    "pick": {name: pick[name].num(col) for name in rewards}}
    return out


def gains(scores, base) -> list[float]:
    return [(s - b) / b * 100.0 for s, b in zip(scores, base)]


def spectra(src: dict, rl: dict) -> dict:
    """Fig. 7: relative gain over the base model (%) on each benchmark, for ProbScore and SpectraReward."""
    out = {}
    for key in ("flux", "zimage"):
        rows = src["scores"][key]
        for name, tab in (("Base", "Base (w/o RL)"), ("ProbScore", "ProbScore")):
            expect(rows[name] == rl[key]["scores"][tab], "sources/promptscore_spectra.json: "
                   f"the {name} row of {key} differs from Tab. 1; refresh the snapshot")
        out[key] = {name: [rnd(g, 2) for g in gains(rows[name], rows["Base"])]
                    for name in ("ProbScore", "SpectraReward")}
    return out


def scaling(paper: Paper, src: dict) -> dict:
    """Tab. 3 and Fig. 8. The box plots summarize the seven benchmark scores on the figure's 0-100 scale, which maps
    the two five-point benchmarks as (s - 1) / 4 x 100; `box` holds each box as drawn (quartiles by linear
    interpolation, whiskers at the extremes)."""
    label = "tab:reward_backbone_correlation"
    rows = tex_table(paper.text("sections/reward.tex"), label)
    check_header(rows[0], ["Backbone", "Mean"] + BENCH_NAMES, label)
    names = ["Qwen3.5-4B", "Qwen3.5-9B", "Qwen3.5-27B", "Gemma-4-31B", "GLM-5.3-Flash"]
    found = [r.text(0) for r in rows[1:]]
    expect(found == names, f"{label}: rows are {found}, expected {names}")
    keys = ["4B", "9B", "27B", "31B", "320B"]
    out = {"backbones": [{"key": k, "name": r.text(0), "meanR": r.num(1), "r": r.nums(range(2, 9))}
                         for k, r in zip(keys, rows[1:])], "box": {}}
    five_point = [i for i, k in enumerate(BENCH_KEYS) if k in src["fivePoint"]]
    for key in ("flux", "zimage"):
        expect(list(src["scores"][key]) == ["Base"] + keys, f"sources/reward_scaling.json: rows of {key}")
        out[key], out["box"][key] = {}, {}
        for name, scores in src["scores"][key].items():
            plotted = [(s - 1) / 4 * 100 if i in five_point else s for i, s in enumerate(scores)]
            out[key][name] = [rnd(v, 3) for v in plotted]
            stats = np.percentile(plotted, [0, 25, 50, 75, 100])
            out["box"][key][name] = {k: rnd(v, 3) for k, v in zip(("min", "q1", "med", "q3", "max"), stats)}
    return out


# ----------------------------------------------------------------------------------------- Sec. 5: corpus
def corpus(paper: Paper) -> dict:
    """The corpus sizes printed in Sec. 5.1."""
    tex = paper.text("sections/dataset.tex")

    def find(pattern: str) -> tuple:
        m = re.search(pattern, tex)
        expect(m is not None, f"Sec. 5.1 no longer contains a sentence matching {pattern!r}")
        return m.groups()

    total, words = find(r"roughly \$(\d+)\$M prompts averaging \$(\d+)\$ words")
    unique, = find(r"retain \$(\d+)\$K unique candidates")
    kept, = find(r"refined set of (?:about )?\$(\d+)\$K prompts designated")
    long_words, = find(r"into four parallel prompts averaging roughly \$(\d+)\$ words")
    return {"funnel": [{"n": f"{total}M", "what": f"Fine-T2I prompts, averaging {words} words"},
                       {"n": f"{unique}K", "what": "unique candidates after similarity-aware deduplication"},
                       {"n": f"{kept}K", "what": "prompts kept by the Qwen3.5-27B filter: Imago-Short"}],
            "expansion": {"designs": 4, "words": int(long_words)}}


def _save_xref(doc, xref: int, out: Path, quality: int = 90) -> None:
    pix = pymupdf.Pixmap(doc, xref)
    if pix.n - pix.alpha > 3 or pix.alpha:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix) if pix.n - pix.alpha > 3 else pymupdf.Pixmap(pix, 0)
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB").save(out, "WEBP", quality=quality, method=6)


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


def designs(paper: Paper, write_images: bool) -> dict:
    """Fig. 9: one seed prompt expanded into four designs. Text colours mark the scene-graph primitives; the regions
    and image numbers below are those of fig/prompt_type_example.pdf."""
    doc = paper.pdf("prompt_type_example")
    page = doc[0]
    kinds = {0x007DE3: "entity", 0x009605: "attribute", 0xBF8F00: "relation"}
    layout = [  # (key, name, text region, embedded image xref)
        ("seed", "Seed prompt", (700, 360, 1010, 470), 24),
        ("balanced", "Balanced", (1000, 320, 1480, 470), 49),
        ("entity", "Entity-centric", (240, 15, 710, 170), 38),
        ("attribute", "Attribute-centric", (240, 320, 710, 470), 55),
        ("relation", "Relation-centric", (1000, 15, 1480, 170), 61),
    ]
    out = []
    for key, name, region, xref in layout:
        segments = _segments(_lines_in(page, pymupdf.Rect(*region), kinds))
        expect(bool(segments), f"Fig. 9: no text found for the {name} prompt; fig/prompt_type_example.pdf has changed")
        expect(key == "seed" or any("k" in s for s in segments),
               f"Fig. 9: the {name} prompt has no highlights; fig/prompt_type_example.pdf has changed")
        path = f"static/img/corpus/{key}.webp"
        if write_images:
            _save_xref(doc, xref, WEB / path)
        out.append({"key": key, "name": name, "segments": segments, "img": path})
    return {"designs": out}


def design_gain(src: dict) -> dict:
    """Fig. 10: relative gain over the base model (%) by skill category and overall, per prompt design."""
    expect(len(src["categories"]) == 5 and len(src["designs"]) == 4, "sources/prompt_type.json: categories or designs")
    gain = {key: {d: [rnd(v, 2) for v in src["gain"][key][d]] for d in src["designs"]} for key in ("flux", "zimage")}
    return {"designs": src["designs"], "categories": src["categories"], **gain}


def prompt_length(paper: Paper) -> dict:
    """Tab. 4: Imago-Short against Imago-Long, native scales."""
    rows = ["Base (w/o RL)", "Imago-Short", "Imago-Long"]
    tab = study_table(paper, "sections/dataset.tex", "tab:prompt_length", ["Training Corpus"] + BENCH_NAMES, rows, TWO)
    return {"rows": rows, **{key: {name: tab[key][name].nums(SCORES) for name in rows} for key in tab}}


def curriculum(src: dict) -> dict:
    """Fig. 11: mean relative gain (%) of the five schedules, single-stage and two-stage, as printed on the bars."""
    expect(len(src["schedules"]) == 5, "sources/curriculum_reset.json: expected five schedules")
    return {"schedules": src["schedules"], **{key: src["gain"][key] for key in ("flux", "zimage")}}


# --------------------------------------------------------------------------------------- Sec. 6: sampling
def gain_table(paper: Paper, label: str, first: str, rows: list[str]) -> dict:
    """Tabs. 5 and 7: the rows named `rows` of each model block, with their mean relative gain (%)."""
    names = ["Base (w/o RL)", "Independent Sampling", rows[-1]]
    tab = study_table(paper, "sections/alg.tex", label, [first] + BENCH_NAMES + ["Mean Gain (%)"], names, THREE)
    return {"rows": rows, **{key: {name: {"scores": tab[key][name].nums(SCORES), "gain": tab[key][name].num(8)}
                                   for name in rows} for key in tab}}


def tree(paper: Paper, speed: dict, gradvar: dict, norm: dict) -> dict:
    """Tree sampling: Figs. 15, 16 and 14, Tab. 5 and the per-step speedups of Tab. 18."""
    out = {"speedup": {}, "gradvar": {}, "norm": {}}
    for key in ("flux", "zimage", "sana"):
        # Fig. 15: mean relative gain against GPU hours; `faster` is the ratio of GPU hours at which the linearly
        # interpolated tree-sampling curve first reaches the final gain of independent sampling.
        t, s = np.array(speed["curves"][key]["tree"]), np.array(speed["curves"][key]["independent"])
        target = s[-1, 1]
        k = int(np.argmax(t[:, 1] >= target))
        expect(t[k, 1] >= target and k > 0,
               f"sources/branch_speedup.json: the tree-sampling curve of {key} does not cross the final gain")
        reach = t[k - 1, 0] + (target - t[k - 1, 1]) / (t[k, 1] - t[k - 1, 1]) * (t[k, 0] - t[k - 1, 0])
        out["speedup"][key] = {"independent": s.tolist(), "tree": t.tolist(), "faster": printed(s[-1, 0] / reach)}

        # Fig. 16: per-group reward gradients on two random directions; the 2-sigma ellipse of each cloud as drawn
        # (semi-axes rx, ry; rx along angleDeg) and the reduction in total variance, the trace of the covariance.
        cloud = {}
        for name in ("independent", "tree"):
            cov = np.array(gradvar["ellipse"][key][name]["cov"])
            w, v = np.linalg.eigh(cov)
            cx, cy = gradvar["ellipse"][key][name]["center"]
            cloud[name] = {"pts": gradvar["points"][key][name],
                           "ellipse": {"cx": rnd(cx, 4), "cy": rnd(cy, 4), "rx": rnd(2 * np.sqrt(w[1]), 4),
                                       "ry": rnd(2 * np.sqrt(w[0]), 4),
                                       "angleDeg": rnd(np.degrees(np.arctan2(v[1, 1], v[0, 1])), 2)}}
        trace = {name: np.trace(np.array(gradvar["ellipse"][key][name]["cov"])) for name in cloud}
        reduction = 100 * (1 - trace["tree"] / trace["independent"])
        out["gradvar"][key] = {**cloud, "reduction": int(printed(reduction, 0))}

        # Fig. 14: the norm ratio at the saved checkpoints (rhoSteps) and the smoothed training reward (steps),
        # tree sampling without (plain) and with (reg) NormReg; `end` holds the values printed at the line ends.
        m = norm[key]
        out["norm"][key] = {
            "steps": m["rewardSteps"], "reward": {k: m["reward"][k] for k in ("plain", "reg")},
            "rhoSteps": m["rhoSteps"], "rho": {k: [rnd(v, 4) for v in m["rho"][k]] for k in ("plain", "reg")},
            "end": {"rho": {k: printed(m["rho"][k][-1]) for k in ("plain", "reg")},
                    "reward": {k: printed(m["rewardEnd"][k]) for k in ("plain", "reg")}}}

    out["table"] = gain_table(paper, "tab:branch_sampling", "Sampling Method",
                              ["Base (w/o RL)", "Independent Sampling", "Tree Sampling"])
    out["perStep"] = per_step(paper)
    return out


def per_step(paper: Paper) -> dict:
    """Tab. 18: per-step speedup of tree sampling (rollout and update, without NormReg)."""
    label = "tab:app_branch_timing"
    rows = tex_table(paper.text("sections/appendix/tree_analysis.tex"), label)
    data = {r.text(0): r for r in rows if len(r) == 9 and r.text(0) in STUDY}
    expect(list(data) == THREE and rows[0].text(len(rows[0]) - 1) == "Speedup",
           f"{label}: expected one nine-column row per base model, ending in Speedup")
    return {STUDY[name]: row.num(8) for name, row in data.items()}


def dave(paper: Paper, collapse: dict, norm: dict) -> dict:
    """DAVE: Figs. 17 and 18, Tabs. 6 and 7."""
    out = {"collapse": {}, "init": {}, "norm": {}}
    for key in ("flux", "zimage", "sana"):
        # Fig. 17: the smoothed training reward and DreamSim diversity under independent sampling.
        out["collapse"][key] = {k: collapse[key][k] for k in ("steps", "reward", "diversity")}
        # Fig. 18: the smoothed norm ratio under DAVE without (plain) and with (reg) NormReg; `end` as printed.
        m = norm[key]
        out["norm"][key] = {"steps": m["steps"], "rho": {k: m["rho"][k] for k in ("plain", "reg")},
                            "end": {k: printed(m["rho"][k][-1]) for k in ("plain", "reg")}}

    # Tab. 6: DreamSim diversity and ProbScore of the initial rollouts, independent sampling and + DAVE.
    label = "tab:dave_init"
    rows = tex_table(paper.text("sections/alg.tex"), label)
    check_header(rows[1], ["Backbone", "Independent", "+ DAVE", "Independent", "+ DAVE"], label)
    expect([r.text(0) for r in rows[2:]] == THREE, f"{label}: rows are {[r.text(0) for r in rows[2:]]}")
    for row in rows[2:]:
        change = [re.fullmatch(r"[\d.]+ \[([+-][\d.]+)%\]", row.text(i)) for i in (2, 4)]
        expect(all(change), f"{label}: the + DAVE cells of {row.text(0)} are not 'value [change%]'")
        out["init"][STUDY[row.text(0)]] = {"div": row.nums((1, 2)), "divGain": float(change[0].group(1)),
                                            "prob": row.nums((3, 4)), "probGain": float(change[1].group(1))}

    out["table"] = gain_table(paper, "tab:dave_ng_ablation", "Sampling Method", ["Independent Sampling", "+ DAVE"])
    return out


def combined(paper: Paper) -> dict:
    """Tab. 8: per-step speedup, native-scale scores and mean gain (%) over independent sampling."""
    rows = ["Independent", "Tree", "Tree + DAVE"]
    tab = study_table(paper, "sections/alg.tex", "tab:alg_combined",
                      ["Method", "Speedup"] + BENCH_NAMES + ["Mean Gain (%)"], rows, THREE)
    return {"rows": rows, **{key: {name: {"speedup": r.num(1), "scores": r.nums(range(2, 9)), "gain": r.num(9)}
                                   for name, r in tab[key].items()} for key in tab}}


# ------------------------------------------------------------------------------------------ Sec. 7: Imago
def recipe(paper: Paper) -> list[dict]:
    """Tab. 24: the four full-parameter runs, cells as printed."""
    label = "tab:combined_imago_configs"
    rows = tex_table(paper.text("sections/appendix/unified_imago.tex"), label)
    head = ["Model", "Corpus", "Steps", "Prompts / Step", "Learning Rate", "Branch Window"]
    expect([rows[0].text(i) for i in range(6)] == head and len(rows[0]) == 8, f"{label}: the header has changed")
    full = [block for title, block in blocks(rows[1:], label) if title and title.startswith("Full-Parameter")]
    expect(len(full) == 1 and len(full[0]) == 4, f"{label}: expected four full-parameter runs")
    out = []
    for row in full[0]:
        model, _, base = row.text(0).partition(", ")
        expect(model.startswith("Imago-") and base, f"{label}: cell {row.text(0)!r} is not 'Imago-NB, base model'")
        out.append({"model": model, "base": base, "corpus": row.text(1), "steps": row.text(2),
                    "promptsPerStep": int(row.num(3)), "lr": row.text(4), "branchWindow": row.text(5),
                    "daveSteps": row.text(6).replace(",…,", ", …, "), "betaNorm": row.text(7)})
    return out


MAIN_COLS = ["mean", "tcb", "tiif", "sge", "shortAvg", "core", "lpd", "mediumAvg", "at2i", "lbt", "longAvg", "db"]


def main_table(paper: Paper, runs: list[dict]) -> dict:
    """Tab. 9, every row in the paper's order. An Imago row names the row of its base model (from Tab. 24)."""
    label = "tab:main_results"
    rows = tex_table(paper.text("sections/method.tex"), label)
    head = ["", "", "", "TCB", "TIIF", "SGE", "Avg.", "CoRe", "LPD", "Avg.", "AT2I", "LBT", "Avg.", "DB"]
    check_header(rows[1], head, label)
    base_of = {r["model"]: r["base"] for r in runs}
    groups, decimals = [], None
    for title, block in blocks(rows[2:], label):
        group = {"title": title, "rows": []}
        for row in block:
            expect(len(row) == 14, f"{label}: row {row.text(0)!r} has {len(row)} cells, expected 14")
            size = re.fullmatch(r"(\d+)B|–", row.text(1))
            expect(size is not None, f"{label}: size {row.text(1)!r} of {row.text(0)}")
            places = [len(row.text(i).partition(".")[2]) for i in range(2, 14)]
            decimals = decimals or places
            expect(places == decimals, f"{label}: {row.text(0)} is not printed with {decimals} decimals")
            group["rows"].append({"name": row.text(0), "size": int(size.group(1)) if size.group(1) else None,
                                  "v": row.nums(range(2, 14)), "bold": [row.bold(i) for i in range(2, 14)],
                                  "imago": row.text(0).startswith("Imago-"), "base": None})
        for r in group["rows"]:
            if r["imago"]:
                expect(r["name"] in base_of, f"{label}: {r['name']} is not among the runs of Tab. 24")
                full = base_of[r["name"]]                  # e.g. FLUX.2-Klein-Base-4B for the row FLUX.2-Klein-Base
                cands = [o["name"] for o in group["rows"]
                         if not o["imago"] and (full == o["name"] or full.startswith(o["name"] + "-"))]
                expect(bool(cands), f"{label}: the block of {r['name']} has no row for its base model {full}")
                r["base"] = max(cands, key=len)
        groups.append(group)
    n = sum(len(g["rows"]) for g in groups)
    expect(n == 30 and sum(r["imago"] for g in groups for r in g["rows"]) == 4,
           f"{label}: {n} rows, expected 26 baselines and four Imago models")
    return {"cols": MAIN_COLS, "groups": groups, "decimals": decimals}


def teaser(src: dict) -> dict:
    """Fig. 1 as drawn: x is the position across the release-date axis, in [0, 1]."""
    lo, hi = src["xRange"]

    def pos(x: float) -> float:
        return rnd((x - lo) / (hi - lo), 4)

    return {"yRange": src["yRange"], "yTicks": src["yTicks"],
            "xTicks": [{"x": pos(t["x"]), "label": t["label"]} for t in src["xTicks"]],
            "sota": src["sota"],
            "points": [{"name": p["name"], "x": pos(p["x"]), "y": p["y"], "sizeB": p["sizeB"], "kind": p["kind"],
                        "row": p["row"]} for p in src["points"]],
            "arrows": src["arrows"]}


# -------------------------------------------------------------------------------- qualitative figures
QUAL = {"gallery": "imago_gallery", "reward": "qual_reward", "regimes": "qual_regimes", "errors": "qual_errors",
        "appeal2b": "qual_appeal_2b", "appeal4b": "qual_appeal_4b", "appeal6b": "qual_appeal_6b",
        "appeal8b": "qual_appeal_8b"}                             # key on the page: file in the paper's fig/
QUAL_WIDTH, QUAL_FULL_WIDTH, QUAL_QUALITY = 1760, 2640, 82


def qual(paper: Paper, write_images: bool) -> dict:
    """Each qualitative figure of the paper as an image: `src` at 1760 px wide, `full` at 2640 px for the enlarged
    view. The page is rasterized at twice the larger size and reduced, which keeps the small text clean."""
    out = {}
    for key, name in QUAL.items():
        doc = paper.pdf(name)
        expect(len(doc) == 1, f"fig/{name}.pdf has {len(doc)} pages, expected one")
        page = doc[0]
        aspect = page.rect.height / page.rect.width
        sizes = {"": (QUAL_WIDTH, round(QUAL_WIDTH * aspect)),
                 "@2x": (QUAL_FULL_WIDTH, round(QUAL_FULL_WIDTH * aspect))}
        if write_images:
            zoom = 2 * QUAL_FULL_WIDTH / page.rect.width
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            big = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            for suffix, size in sizes.items():
                path = WEB / "static" / "img" / "qual" / f"{key}{suffix}.webp"
                path.parent.mkdir(parents=True, exist_ok=True)
                big.resize(size, Image.LANCZOS).save(path, "WEBP", quality=QUAL_QUALITY, method=6)
        out[key] = {"src": f"static/img/qual/{key}.webp", "full": f"static/img/qual/{key}@2x.webp",
                    "w": sizes[""][0], "h": sizes[""][1]}
    return out


# ------------------------------------------------------------------------------------------------------- main
def build(paper: Paper, write_images: bool) -> dict:
    """window.PAPER."""
    cross = source("cross_model", ["models", "judge", "rewards", "probscore"])
    tab10 = tex_table(paper.text("sections/appendix/eval_details.tex"), "tab:eval_generation_settings")
    listed = [row.text(i) for row in tab10[1:] for i in (0, 4)]
    expect(sorted(listed) == sorted(cross["models"]), "sources/cross_model.json does not hold the models of Tab. 10: "
           f"{sorted(set(listed) ^ set(cross['models']))}")
    expect(all(len(cross["judge"][b]) == len(listed) for b in BENCH_KEYS), "sources/cross_model.json: judge scores")

    rl = reward_rl(paper)
    runs = recipe(paper)
    return {
        "meta": {"paperCommit": paper.commit, "built": datetime.date.today().isoformat()},
        "benchmarks": benchmarks(paper, cross),
        "nModels": len(cross["models"]),
        "prefEval": pref_eval(cross),
        "rewardAlign": reward_align(cross),
        "families": families(cross),
        "rewardRL": rl,
        "spectra": spectra(source("promptscore_spectra", ["scores"]), rl),
        "scaling": scaling(paper, source("reward_scaling", ["scores", "fivePoint"])),
        "corpus": corpus(paper),
        "designs": designs(paper, write_images),
        "designGain": design_gain(source("prompt_type", ["designs", "categories", "gain"])),
        "promptLength": prompt_length(paper),
        "curriculum": curriculum(source("curriculum_reset", ["schedules", "gain"])),
        "tree": tree(paper, source("branch_speedup", ["curves"]), source("branch_grad_var", ["points", "ellipse"]),
                     source("branch_instability_ng", ["flux", "zimage", "sana"])),
        "dave": dave(paper, source("rl_diversity_collapse", ["flux", "zimage", "sana"]),
                     source("norm_ratio", ["flux", "zimage", "sana"])),
        "combined": combined(paper),
        "main": main_table(paper, runs),
        "teaser": teaser(source("teaser", ["xRange", "yRange", "points", "arrows"])),
        "recipe": runs,
        "qual": qual(paper, write_images),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-images", action="store_true", help="write the data file only")
    args = ap.parse_args()
    paper = Paper(source_dir("IMAGO_PAPER", "the paper's LaTeX repository (sections/*.tex, fig/*.pdf)"))
    data = build(paper, not args.no_images)
    OUT_JS.parent.mkdir(parents=True, exist_ok=True)
    OUT_JS.write_text("/* Generated by scripts/build.py from the paper sources. Do not edit by hand. */\n"
                      "window.PAPER = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"wrote {OUT_JS.relative_to(WEB)} ({OUT_JS.stat().st_size / 1024:.1f} KB) "
          f"from the paper at {paper.commit or 'its working files'}"
          + ("" if args.no_images else f", {2 * len(QUAL)} figure images and the Fig. 9 images"))


if __name__ == "__main__":
    main()
