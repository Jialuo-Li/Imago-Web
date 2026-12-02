"""The qualitative galleries of the page (window.PAPER.gallery), read from the paper's figure PDFs.

The eight figures are vector PDFs: every picture is an embedded image with a placement rectangle, and everything
drawn over or around the pictures is text or a simple path. This module reads that back as data:

    tile      an embedded image; the part of it that the figure shows, and where on the page it sits
    pill      the label on a tile (Comic Relief; bold for the Imago model or ProbScore)
    disc      the small white chevron disc on the seam between the two tiles of a pair (base first, then Imago)
    badge     the small red (cross) or blue (check) circle in a tile's corner
    box       a rectangle stroked in the figure's red, drawn on a tile
    strip     a tinted rectangle with a prompt under a pair or a group (italic text; highlighted phrases are bold red)
    block     a tinted rectangle with a title (a column of Fig. 21, a band of Fig. 22, an error type of Fig. 23)

`structure` returns the galleries in the shape the page uses, and `gallery` adds the image files:

    static/img/gallery/<figure>/<id>.webp       long side at most 480 px
    static/img/gallery/<figure>/<id>@2x.webp    long side at most 1280 px, for the enlarged view

<id> names a tile by its place in the figure (p03_base: the base tile of the third pair; g2_hpsv3: the HPSv3 tile
of the second group), so it stays the same when the picture in that place is exchanged.

The paper's PDFs embed the pictures at the size they are printed. Where the picture a tile was made from is at
hand, the committed files are cut from that picture, exactly as the tile is, at up to 1280 px;
scripts/sources/gallery.json lists those tiles. A build keeps the committed files of a tile as long as they show
what the PDF shows (`difference` at most SAME_PICTURE); otherwise it writes the embedded picture, and the tile is
`lowres`. A figure that does not have the expected shape stops the build with a message.
"""
from __future__ import annotations

import colorsys
import io
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image

WEB = Path(__file__).resolve().parent.parent
ORIGINALS = Path(__file__).resolve().parent / "sources" / "gallery.json"
DIR = "static/img/gallery"

# Key on the page: file in the paper's fig/ directory.
FIGURES = {"hero": "imago_gallery", "reward": "qual_reward", "regimes": "qual_regimes", "errors": "qual_errors",
           "appeal2b": "qual_appeal_2b", "appeal4b": "qual_appeal_4b", "appeal6b": "qual_appeal_6b",
           "appeal8b": "qual_appeal_8b"}
APPEAL = ("2b", "4b", "6b", "8b")
REWARDS = ["Base", "CLIPScore", "UnifiedReward", "HPSv3", "ProbScore"]      # the tiles of a group of Fig. 21
REGIMES = ["short", "medium", "long"]

RED, BLUE, WHITE = (0.86, 0.13, 0.13), (0.23, 0.51, 0.96), (1.0, 1.0, 1.0)
SRC_SIDE, FULL_SIDE = 480, 1280            # longest side of the two files of a tile, in pixels
SRC_QUALITY, FULL_QUALITY = 80, 84         # WebP quality of the two files
COMPARE_SIDE = 64                          # pictures are compared at this size (longest side)
SAME_PICTURE = 3.0                         # largest `difference` at which a file still shows its tile
FAITHFUL = 2.0                             # a lossy file that differs more from its picture is stored exactly


def fail(message: str):
    sys.exit(f"build.py: {message}")


def expect(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


# ----------------------------------------------------------------------------------------- reading a figure
@dataclass
class Tile:
    xref: int                      # the embedded image
    placed: pymupdf.Rect           # where the whole image is placed
    rect: pymupdf.Rect             # the part of it the page shows (placement, clipped)
    label: str = ""
    bold: bool = False
    verdict: str | None = None
    boxes: list = field(default_factory=list)
    id: str = ""

    @property
    def area(self) -> float:
        return self.rect.width * self.rect.height


@dataclass
class Span:
    text: str
    font: str
    red: bool
    upright: bool                  # horizontal text; the labels beside groups and bands run bottom to top
    rect: pymupdf.Rect

    @property
    def centre(self) -> pymupdf.Point:
        return (self.rect.tl + self.rect.br) / 2


@dataclass
class Patch:
    """A filled rectangle with text in it: a prompt strip or a title block."""
    rect: pymupdf.Rect
    fill: tuple
    spans: list


def _is(colour, ref) -> bool:
    return colour is not None and all(abs(a - b) < 0.02 for a, b in zip(colour, ref))


def _round_shape(g: dict) -> bool:
    r = g["rect"]
    return abs(r.width - r.height) < 0.3 and any(item[0] == "c" for item in g["items"])


class Figure:
    """One figure PDF, taken apart."""

    def __init__(self, doc, name: str):
        self.name, self.doc = name, doc
        expect(len(doc) == 1, f"fig/{name}.pdf has {len(doc)} pages, expected one")
        page = doc[0]
        expect(page.rotation == 0, f"fig/{name}.pdf: the page is rotated")
        self.bounds, self.width, self.height = page.rect, page.rect.width, page.rect.height

        self.spans = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for s in line["spans"]:
                    if s["text"].strip():
                        self.spans.append(Span(s["text"], s["font"], _is(pymupdf.sRGB_to_pdf(s["color"]), RED),
                                               abs(line["dir"][0] - 1) < 1e-3, pymupdf.Rect(s["bbox"])))
        shapes = page.get_drawings()
        clips = [g["scissor"] for g in page.get_drawings(extended=True) if g["type"] == "clip"]

        # Tiles: each image once; a clip path that lies inside an image's placement cuts the tile out of it.
        self.tiles = []
        for info in page.get_image_info(xrefs=True):
            placed = pymupdf.Rect(info["bbox"])
            inside = [c for c in clips if c.width < 0.98 * self.width or c.height < 0.98 * self.height]
            inside = [c for c in inside if abs(c & placed) > 0.9 * abs(c)]
            expect(len(inside) <= 1, f"fig/{name}.pdf: an image is cut by {len(inside)} clip paths")
            shown = (placed & inside[0] if inside else placed) & self.bounds
            expect(info["xref"] > 0 and shown.width > 5 and shown.height > 5, f"fig/{name}.pdf: an image is not shown")
            self.tiles.append(Tile(info["xref"], placed, shown))
        expect(len({t.xref for t in self.tiles}) == len(self.tiles), f"fig/{name}.pdf: an image is placed twice")
        for a in self.tiles:
            expect(not any(abs(a.rect & b.rect) > 0.5 for b in self.tiles if b is not a),
                   f"fig/{name}.pdf: two tiles overlap")

        # What is drawn on the tiles: pills (text), badges, red boxes.
        for s in self.spans:
            if "ComicRelief" in s.font and s.upright:
                on = [t for t in self.tiles if t.rect.contains(s.centre)]
                if on:
                    expect(not on[0].label, f"fig/{name}.pdf: a tile carries two labels ({on[0].label}, {s.text})")
                    on[0].label, on[0].bold = s.text.strip(), "Bold" in s.font
        expect(all(t.label for t in self.tiles), f"fig/{name}.pdf: a tile has no label")
        self.stray_boxes = []
        for g in shapes:
            r, centre = g["rect"], (g["rect"].tl + g["rect"].br) / 2
            on = [t for t in self.tiles if t.rect.contains(centre)]
            if _round_shape(g) and r.width < 14 and (_is(g.get("fill"), RED) or _is(g.get("fill"), BLUE)):
                expect(len(on) == 1 and on[0].verdict is None, f"fig/{name}.pdf: a badge is not on one tile")
                on[0].verdict = "bad" if _is(g["fill"], RED) else "good"
            elif _is(g.get("color"), RED) and g.get("fill") is None and [i[0] for i in g["items"]] == ["re"]:
                expect(len(on) == 1, f"fig/{name}.pdf: a red box is not on one tile")
                t = on[0].rect
                box = [(r.x0 - t.x0) / t.width, (r.y0 - t.y0) / t.height, r.width / t.width, r.height / t.height]
                if min(box[0], box[1]) < 0 or box[0] + box[2] > 1 or box[1] + box[3] > 1:
                    self.stray_boxes.append((on[0], [round(v, 4) for v in box]))
                x0, y0 = max(box[0], 0.0), max(box[1], 0.0)
                on[0].boxes.append([round(v, 4) for v in
                                    (x0, y0, min(box[0] + box[2], 1.0) - x0, min(box[1] + box[3], 1.0) - y0)])
        for t in self.tiles:
            t.boxes.sort(key=lambda b: (b[1], b[0]))

        # Chevron discs: white, round, on the seam between two tiles of the same size.
        self.pairs = []
        for g in shapes:
            if not (_is(g.get("fill"), WHITE) and _round_shape(g) and 3 < g["rect"].width < 30):
                continue
            centre = (g["rect"].tl + g["rect"].br) / 2
            near = sorted(self.tiles, key=lambda t: _distance(t.rect, centre))[:2]
            a, b = sorted(near, key=lambda t: (round(t.rect.y0), t.rect.x0))
            expect(_distance(b.rect, centre) < 4 and abs(a.rect.width - b.rect.width) < 0.5
                   and abs(a.rect.height - b.rect.height) < 0.5, f"fig/{name}.pdf: a chevron is not between two tiles "
                   "of the same size")
            expect(not a.bold and b.bold, f"fig/{name}.pdf: the pair {a.label} / {b.label} is not base, then Imago")
            self.pairs.append((a, b))
        paired = [t for pair in self.pairs for t in pair]
        expect(len(set(map(id, paired))) == len(paired), f"fig/{name}.pdf: a tile belongs to two pairs")

        # Tinted rectangles with text: prompt strips (italic) and title blocks.
        self.strips, self.blocks = [], []
        for g in shapes:
            if g.get("fill") is None or _is(g["fill"], WHITE) or [i[0] for i in g["items"]] != ["re"]:
                continue
            inside = [s for s in self.spans if g["rect"].contains(s.centre)
                      and not any(t.rect.contains(s.centre) for t in self.tiles)]
            if inside and all("Italic" in s.font for s in inside):
                self.strips.append(Patch(g["rect"], g["fill"], inside))
            elif inside:
                self.blocks.append(Patch(g["rect"], g["fill"], inside))

    def unpaired(self) -> list[Tile]:
        paired = {id(t) for pair in self.pairs for t in pair}
        return [t for t in self.tiles if id(t) not in paired]

    def strip_under(self, rect: pymupdf.Rect, what: str) -> Patch:
        """The prompt strip directly under `rect`, as wide as it."""
        found = [s for s in self.strips if abs(s.rect.x0 - rect.x0) < 1.5 and abs(s.rect.x1 - rect.x1) < 1.5
                 and -0.5 < s.rect.y0 - rect.y1 < 6]
        expect(len(found) == 1, f"fig/{self.name}.pdf: {len(found)} prompt strips under {what}")
        return found[0]


def _distance(r: pymupdf.Rect, p: pymupdf.Point) -> float:
    return float(np.hypot(max(r.x0 - p.x, 0, p.x - r.x1), max(r.y0 - p.y, 0, p.y - r.y1)))


def _hue(colour) -> float:
    return colorsys.rgb_to_hsv(*colour)[0]


def _same_hue(a, b) -> bool:
    d = abs(_hue(a) - _hue(b))
    return min(d, 1 - d) < 0.04


def _lines(spans: list[Span]) -> list[list[Span]]:
    """Spans in reading order, by line."""
    lines: list[list[Span]] = []
    for s in sorted(spans, key=lambda s: (s.rect.y0 + s.rect.y1, s.rect.x0)):
        if lines and abs((s.rect.y0 + s.rect.y1) - (lines[-1][0].rect.y0 + lines[-1][0].rect.y1)) < s.rect.height:
            lines[-1].append(s)
        else:
            lines.append([s])
    return [sorted(line, key=lambda s: s.rect.x0) for line in lines]


def prompt(strip: Patch) -> list[dict]:
    """The text of a prompt strip as segments {t, hl}: lines joined by a space, a phrase highlighted across a line
    end kept as one segment, and the spaces around a highlighted phrase left outside it."""
    parts: list[list] = []                                   # [text, highlighted]
    for line in _lines(strip.spans):
        if parts and not parts[-1][0].endswith(" "):
            parts[-1][0] += " "
        for s in line:
            if parts and parts[-1][1] == s.red:
                parts[-1][0] += s.text
            else:
                parts.append([s.text, s.red])
    out: list[dict] = []
    for i, (text, red) in enumerate(parts):
        text = re.sub(r"\s+", " ", text)
        if red:                                              # the spaces at its ends go to the plain neighbours
            if text.startswith(" ") and out:
                out[-1]["t"] += " "
            if text.endswith(" ") and i + 1 < len(parts):
                parts[i + 1][0] = " " + parts[i + 1][0]
            text = text.strip()
        if text:
            out.append({"t": text, "hl": red})
    expect(bool(out), "a prompt strip without text")
    out[0]["t"], out[-1]["t"] = out[0]["t"].lstrip(), out[-1]["t"].rstrip()
    for seg in out:
        seg["t"] = re.sub(r"\s+", " ", seg["t"])
    return out


def _words(spans: list[Span]) -> str:
    return " ".join(" ".join(s.text.split()) for line in _lines(spans) for s in line)


def _reading_order(rects: list[pymupdf.Rect]) -> list[int]:
    """Indices of the rectangles row by row (top to bottom), left to right within a row. A rectangle belongs to the
    row whose first rectangle it starts beside (above that one's middle)."""
    rows: list[list[int]] = []
    for i in sorted(range(len(rects)), key=lambda i: (rects[i].y0, rects[i].x0)):
        first = rects[rows[-1][0]] if rows else None
        if first is not None and rects[i].y0 < (first.y0 + first.y1) / 2:
            rows[-1].append(i)
        else:
            rows.append([i])
    return [i for row in rows for i in sorted(row, key=lambda i: rects[i].x0)]


def _large_first(pairs: list) -> list:
    """The pair with the largest tiles, then the others top to bottom, left to right."""
    large = max(pairs, key=lambda p: p[0].area)
    rest = sorted((p for p in pairs if p is not large), key=lambda p: (p[0].rect.y0, p[0].rect.x0))
    return [large] + rest


# ------------------------------------------------------------------------------------------- the structure
def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]", "", label.lower())


def _tile(fig: Figure, key: str, tile: Tile, name: str, role: str) -> dict:
    """A tile as the page reads it; the file fields (w, h, lowres) are filled in by `gallery`."""
    tile.id = f"{key}/{name}"
    r = tile.rect
    return {"src": f"{DIR}/{key}/{name}.webp", "full": f"{DIR}/{key}/{name}@2x.webp", "w": None, "h": None,
            "label": tile.label, "role": role, "verdict": tile.verdict, "boxes": tile.boxes,
            "rect": [round(v, 4) for v in (r.x0 / fig.width, r.y0 / fig.height, r.width / fig.width,
                                           r.height / fig.height)],
            "lowres": None}


def _pair(fig: Figure, key: str, pair: tuple, pair_id: str, with_prompt: bool) -> dict:
    out = {"base": _tile(fig, key, pair[0], f"{pair_id}_base", "base"),
           "ours": _tile(fig, key, pair[1], f"{pair_id}_ours", "ours")}
    if with_prompt:
        out["prompt"] = prompt(fig.strip_under(pair[0].rect | pair[1].rect, _named(pair)))
    return out


def _named(pair: tuple) -> str:
    return f"the pair {pair[0].label} / {pair[1].label}"


def _pairs_only(fig: Figure, key: str, n: int) -> list[dict]:
    """A figure made of pairs alone, in reading order."""
    expect(len(fig.pairs) == n and not fig.unpaired(), f"fig/{fig.name}.pdf: {len(fig.pairs)} pairs and "
           f"{len(fig.unpaired())} single tiles, expected {n} pairs")
    expect(not fig.strips and not fig.blocks, f"fig/{fig.name}.pdf: unexpected text blocks")
    order = _reading_order([a.rect | b.rect for a, b in fig.pairs])
    return [_pair(fig, key, fig.pairs[i], f"p{k + 1:02d}", False) for k, i in enumerate(order)]


def hero(fig: Figure) -> dict:
    """Fig. 3: seven pairs."""
    return {"aspect": round(fig.width / fig.height, 3), "pairs": _pairs_only(fig, "hero", 7)}


def appeal(fig: Figure, key: str, captions: dict) -> dict:
    """Figs. 24-27: ten pairs of one Imago model and its base model, named as in the figure's caption."""
    pairs = _pairs_only(fig, f"appeal{key}", 10)
    expect(fig.name in captions, f"the paper has no caption 'Visual appeal comparison between ...' for {fig.name}.pdf")
    model, base = captions[fig.name]
    expect(all(p["ours"]["label"] == model and base.startswith(p["base"]["label"]) for p in pairs),
           f"fig/{fig.name}.pdf: the labels are not those of {model} and {base}, the models of its caption")
    return {"model": model, "base": base, "aspect": round(fig.width / fig.height, 3), "pairs": pairs}


def reward(fig: Figure) -> dict:
    """Fig. 21: two columns of three groups; a group is five tiles over a prompt strip, its base model beside it."""
    expect(not fig.pairs and len(fig.blocks) == 2 and len(fig.strips) == 6 and len(fig.tiles) == 30,
           f"fig/{fig.name}.pdf: expected two title blocks, six prompt strips and 30 tiles")
    beside = [s for s in fig.spans if not s.upright]
    columns, n = [], 0
    for block in sorted(fig.blocks, key=lambda b: b.rect.x0):
        strips = sorted((s for s in fig.strips if abs(s.rect.x0 - block.rect.x0) < 1.5
                         and abs(s.rect.x1 - block.rect.x1) < 1.5), key=lambda s: s.rect.y0)
        expect(len(strips) == 3, f"fig/{fig.name}.pdf: {len(strips)} groups under '{_words(block.spans)}'")
        groups, top = [], block.rect.y1
        for strip in strips:
            n += 1
            tiles = [t for t in fig.tiles if top - 0.5 < t.rect.y0 and t.rect.y1 < strip.rect.y0 + 0.5
                     and block.rect.x0 - 1.5 < t.rect.x0 and t.rect.x1 < block.rect.x1 + 1.5]
            expect(len(tiles) == 5, f"fig/{fig.name}.pdf: a group of {len(tiles)} tiles")
            small = sorted(sorted(tiles, key=lambda t: t.area)[:3], key=lambda t: t.rect.x0)
            large = sorted(sorted(tiles, key=lambda t: t.area)[3:], key=lambda t: t.rect.x0)
            tiles = small + large
            expect([t.label for t in tiles] == REWARDS and large[0].area > 1.5 * small[2].area,
                   f"fig/{fig.name}.pdf: a group shows {[t.label for t in tiles]}, expected three small tiles "
                   f"and two large ones: {REWARDS}")
            expect([t.verdict for t in tiles] == [None, None, None, "bad", "good"] and not any(
                t.boxes for t in tiles if t.label != "HPSv3"), f"fig/{fig.name}.pdf: badges or boxes of group {n}")
            y0, y1 = min(t.rect.y0 for t in tiles), max(t.rect.y1 for t in tiles)
            model = [s for s in beside if y0 < s.centre.y < y1 and block.rect.x0 - 14 < s.centre.x < block.rect.x0]
            expect(len(model) == 1, f"fig/{fig.name}.pdf: {len(model)} model names beside group {n}")
            groups.append({"model": model[0].text.strip(), "prompt": prompt(strip),
                           "tiles": [_tile(fig, "reward", t, f"g{n}_{_slug(t.label)}", "reward") for t in tiles]})
            top = strip.rect.y1
        columns.append({"title": _words(block.spans), "groups": groups})
    return {"columns": columns}


def regimes(fig: Figure) -> dict:
    """Fig. 22: three bands (prompt-length regimes), each with one large pair and two small ones."""
    expect(len(fig.blocks) == 3 and len(fig.pairs) == 9 and not fig.unpaired() and len(fig.strips) == 9,
           f"fig/{fig.name}.pdf: expected three bands, nine pairs and nine prompt strips")
    groups = []
    for block in sorted(fig.blocks, key=lambda b: b.rect.y0):
        m = re.fullmatch(r"(\w+)\s*[·∙•]\s*(\S+)", _words(block.spans))
        expect(m is not None,
               f"fig/{fig.name}.pdf: the band label {_words(block.spans)!r} is not 'Regime · Benchmark'")
        key = m.group(1).lower()
        pairs = [p for p in fig.pairs if block.rect.y0 - 0.5 < p[0].rect.y0 and p[1].rect.y1 < block.rect.y1 + 0.5]
        expect(len(pairs) == 3, f"fig/{fig.name}.pdf: {len(pairs)} pairs in the band {m.group(1)}")
        groups.append({"regime": key, "title": m.group(1), "bench": m.group(2),
                       "pairs": [_pair(fig, "regimes", p, f"{key}_p{k + 1}", True)
                                 for k, p in enumerate(_large_first(pairs))]})
    expect([g["regime"] for g in groups] == REGIMES,
           f"fig/{fig.name}.pdf: the bands are {[g['title'] for g in groups]}")
    return {"groups": groups}


def errors(fig: Figure) -> dict:
    """Fig. 23: four error types, each a numbered title block with one large pair and two small ones; the pairs of a
    type are those whose prompt strip has the hue of its title block."""
    expect(len(fig.blocks) == 4 and len(fig.pairs) == 12 and not fig.unpaired() and len(fig.strips) == 12,
           f"fig/{fig.name}.pdf: expected four title blocks, twelve pairs and twelve prompt strips")
    under = [(p, fig.strip_under(p[0].rect | p[1].rect, _named(p))) for p in fig.pairs]
    groups = []
    for block in fig.blocks:
        number = [s for s in block.spans if re.fullmatch(r"\d\d", s.text.strip())]
        expect(len(number) == 1, f"fig/{fig.name}.pdf: a title block without a number: {_words(block.spans)!r}")
        n = number[0].text.strip()
        pairs = [p for p, strip in under if _same_hue(strip.fill, block.fill)]
        expect(len(pairs) == 3, f"fig/{fig.name}.pdf: {len(pairs)} pairs in the colour of block {n}")
        expect(all(p[0].verdict == "bad" and p[1].verdict == "good" for p in pairs),
               f"fig/{fig.name}.pdf: a pair of block {n} without its cross and check")
        groups.append({"n": n, "title": _words([s for s in block.spans if s is not number[0]]),
                       "pairs": [_pair(fig, "errors", p, f"g{int(n)}_p{k + 1}", True)
                                 for k, p in enumerate(_large_first(pairs))]})
    groups.sort(key=lambda g: g["n"])
    expect([g["n"] for g in groups] == ["01", "02", "03", "04"],
           f"fig/{fig.name}.pdf: the blocks are numbered {[g['n'] for g in groups]}")
    return {"groups": groups}


def appeal_captions(tex: str) -> dict:
    """{figure file: (Imago model, base model)} from the captions of the visual-appeal figures."""
    found = re.findall(r"\\includegraphics\[[^\]]*\]\{(qual_appeal_\w+)\.pdf\}\s*\\caption\{\\textbf\{Visual appeal "
                       r"comparison between \\emph\{Imago\}-(\w+) and (.+?)\.\}", tex)
    return {name: (f"Imago-{size}", base) for name, size, base in found}


def structure(paper) -> tuple[dict, list]:
    """The galleries without their image files, and their tiles as (entry in the data, tile id, figure, tile)."""
    figs = {key: Figure(paper.pdf(name), name) for key, name in FIGURES.items()}
    captions = appeal_captions(paper.text("sections/appendix/qualitative.tex"))
    data = {"hero": hero(figs["hero"]), "reward": reward(figs["reward"]), "regimes": regimes(figs["regimes"]),
            "errors": errors(figs["errors"]),
            "appeal": {key: appeal(figs[f"appeal{key}"], key, captions) for key in APPEAL}}
    by_id = {t.id: (fig, t) for fig in figs.values() for t in fig.tiles}
    entries = tile_entries(data)
    expect(len(entries) == len(by_id) and all(tile_id(e) in by_id for e in entries),
           "a picture of a qualitative figure is not part of its gallery")
    return data, [(e, tile_id(e), *by_id[tile_id(e)]) for e in entries]


def tile_id(entry: dict) -> str:
    """<figure>/<id> of a tile, the name of its files under static/img/gallery."""
    return entry["src"][len(DIR) + 1:-len(".webp")]


def tile_entries(data: dict) -> list[dict]:
    """Every tile of the galleries, in the order of the data."""
    out = []

    def walk(node) -> None:
        if isinstance(node, dict) and "src" in node and "rect" in node:
            out.append(node)
        elif isinstance(node, (dict, list)):
            for value in (node.values() if isinstance(node, dict) else node):
                walk(value)

    walk(data)
    return out


# ---------------------------------------------------------------------------------------------- the pictures
def whole(fig: Figure, tile: Tile) -> Image.Image:
    """The image embedded for a tile, all of it."""
    return Image.open(io.BytesIO(fig.doc.extract_image(tile.xref)["image"])).convert("RGB")


def shown(tile: Tile, box: tuple) -> tuple[int, int, int, int]:
    """The part of the pixel box `box` (of the embedded image, or of the picture it was made from) that the page
    shows: the tile's rectangle within the placement of the whole image."""
    p, r = tile.placed, tile.rect
    x0, y0, w, h = box[0], box[1], box[2] - box[0], box[3] - box[1]
    return (round(x0 + (r.x0 - p.x0) / p.width * w), round(y0 + (r.y0 - p.y0) / p.height * h),
            round(x0 + (r.x1 - p.x0) / p.width * w), round(y0 + (r.y1 - p.y0) / p.height * h))


def embedded(fig: Figure, tile: Tile) -> Image.Image:
    """The picture of a tile as the PDF holds it: the embedded image, cut to the part the page shows."""
    im = whole(fig, tile)
    box = shown(tile, (0, 0, *im.size))
    return im if box == (0, 0, *im.size) else im.crop(box)


def fit(size: tuple[int, int], side: int) -> tuple[int, int]:
    """`size` reduced so that its longer side is at most `side` (never enlarged)."""
    w, h = size
    k = min(1.0, side / max(w, h))
    return (max(1, round(w * k)), max(1, round(h * k)))


def file_sizes(size: tuple[int, int]) -> tuple[tuple[int, int], tuple[int, int]]:
    """The pixel sizes of the two files (src, full) written for a picture of `size`."""
    full = fit(size, FULL_SIDE)
    return fit(full, SRC_SIDE), full


def difference(picture: Image.Image, tile: Image.Image) -> float:
    """How far a picture is from the picture of a tile: the mean absolute difference of the RGB values (0-255), both
    reduced to COMPARE_SIDE pixels on the long side, where the noise of JPEG and WebP encoding has averaged out.
    Infinite when the proportions differ by more than 1.5%.

    Measured on the 166 tiles of the paper (2026-12): a tile's own files differ from the embedded picture by 0.9
    (median) and at most 1.7; the same picture cut 1% off by 4 or more; the most similar other picture (same prompt,
    another model or seed) by 13 or more."""
    (w, h), (tw, th) = picture.size, tile.size
    if abs(np.log((w / h) / (tw / th))) > 0.015:
        return float("inf")
    size = fit(tile.size, COMPARE_SIDE)
    a, b = (np.asarray(im.convert("RGB").resize(size, Image.LANCZOS), dtype=np.int16) for im in (picture, tile))
    return float(np.abs(a - b).mean())


def save_webp(im: Image.Image, path: Path, quality: int | None) -> None:
    """Write pixels only: no EXIF, ICC profile or XMP. Without a quality the pixels are stored exactly."""
    clean = Image.frombytes("RGB", im.size, im.convert("RGB").tobytes())
    path.parent.mkdir(parents=True, exist_ok=True)
    how = {"lossless": True, "quality": 75} if quality is None else {"quality": quality}
    clean.save(path, "WEBP", method=6, exif=b"", icc_profile=None, xmp=b"", **how)


def write_tile(im: Image.Image, entry: dict) -> None:
    """The two files of a tile from one picture: the original cut like the tile, or the picture embedded in the PDF.
    Where the lossy file strays from the picture (small pixel art, whose colours WebP smears), the pixels are stored
    exactly instead, so that a file always passes for the picture it was written from."""
    for key, size, quality in zip(("src", "full"), file_sizes(im.size), (SRC_QUALITY, FULL_QUALITY)):
        picture = im if size == im.size else im.resize(size, Image.LANCZOS)
        save_webp(picture, WEB / entry[key], quality)
        with Image.open(WEB / entry[key]) as written:
            faithful = difference(written, im) <= FAITHFUL
        if not faithful:
            save_webp(picture, WEB / entry[key], None)


def originals() -> dict:
    """{tile id: [w, h] of its full file} for the tiles whose committed files were cut from the original picture."""
    if not ORIGINALS.is_file():
        return {}
    return json.loads(ORIGINALS.read_text())["tiles"]


def committed(entry: dict, tile_picture: Image.Image) -> tuple[tuple, tuple] | None:
    """The pixel sizes (src, full) of a tile's files when both exist and show the embedded picture."""
    src, full = WEB / entry["src"], WEB / entry["full"]
    if not (src.is_file() and full.is_file()):
        return None
    with Image.open(src) as a, Image.open(full) as b:
        same = ((a.size, b.size) == file_sizes(b.size)
                and difference(a, tile_picture) <= SAME_PICTURE and difference(b, tile_picture) <= SAME_PICTURE)
        return (a.size, b.size) if same else None


def unused_files(data: dict) -> list[Path]:
    """Files under static/img/gallery that no tile names."""
    named = {WEB / e[k] for e in tile_entries(data) for k in ("src", "full")}
    return sorted(f for f in (WEB / DIR).rglob("*") if f.is_file() and f not in named)


def gallery(paper, write_images: bool) -> tuple[dict, dict]:
    """window.PAPER.gallery and a count of what happened to the tiles' files: kept at the resolution of the original
    picture, kept as written from the PDF earlier, or written from the PDF now (and files of tiles that are gone,
    removed)."""
    data, tiles = structure(paper)
    from_original = originals()
    counts = {"tiles": len(tiles), "original": 0, "embedded": 0, "written": 0, "removed": 0}
    for entry, name, fig, tile in tiles:
        picture = embedded(fig, tile)
        kept = committed(entry, picture)
        if kept is None and write_images:                       # no files, or files of another picture
            write_tile(picture, entry)
        (entry["w"], entry["h"]), full = kept or file_sizes(picture.size)
        entry["lowres"] = from_original.get(name) != list(full)
        counts["written" if kept is None else "embedded" if entry["lowres"] else "original"] += 1
    if write_images:
        for stale in unused_files(data):
            stale.unlink()
            counts["removed"] += 1
    return data, counts
