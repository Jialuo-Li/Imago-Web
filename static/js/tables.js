/* The main comparison table (the paper's last table), as a table: every number is visible. The compositional mean
   is also drawn as a dot on a common scale; on an Imago row a line runs from the base model's mean to its own. Hovering a row compares an Imago
   model with its base; hovering a column header explains the benchmark. */
(function () {
  "use strict";
  const I = window.Imago, P = I.P || {};
  const HEAD = { tcb: "TCB", tiif: "TIIF", sge: "SGE", core: "CoRe", lpd: "LPD", at2i: "AT2I", lbt: "LBT", shortAvg: "Avg.", mediumAvg: "Avg.", longAvg: "Avg.", db: "DB" };
  const REGIME = { tcb: "short", tiif: "short", sge: "short", shortAvg: "short", core: "medium", lpd: "medium", mediumAvg: "medium", at2i: "long", lbt: "long", longAvg: "long" };
  const AVG = ["shortAvg", "mediumAvg", "longAvg"];

  I.register("mainTable", (el) => {
    const M = P.main;
    if (!M) return {};
    const wrap = el.querySelector(".table-wrap"), cols = M.cols, dec = M.decimals, B = Object.fromEntries((P.benchmarks || []).map((b) => [b.key, b]));
    const rows = M.groups.flatMap((g) => g.rows), byName = Object.fromEntries(rows.map((r) => [r.name, r]));
    const mi = cols.indexOf("mean"), rest = cols.filter((c) => c !== "mean");
    const means = rows.map((r) => r.v[mi]), lo = Math.floor(d3.min(means) / 5) * 5, hi = Math.ceil(d3.max(means) / 5) * 5;
    const pos = (v) => ((v - lo) / (hi - lo) * 100).toFixed(1);
    const fmt = (r, c) => { const k = cols.indexOf(c), v = r.v[k]; return v == null ? "–" : (+v).toFixed(dec[k]); };
    const span = (name, n, cls) => `<th class="span ${cls}" colspan="${n}"><span class="reg">${name}</span></th>`;
    const tr = (r) => {
      const base = r.imago && byName[r.base], bold = (c) => (r.bold[cols.indexOf(c)] ? " best" : "");
      return `<tr class="${r.imago ? "ours" : ""}" data-name="${I.esc(r.name)}">
        <td class="l">${r.imago ? `<i>${I.esc(r.name)}</i>` : I.esc(r.name)}</td><td class="sz">${r.size ? (/B$/.test(r.size) ? r.size : r.size + "B") : "–"}</td>
        <td class="meanc${bold("mean")}" data-c="mean"><span class="mb">${base ? `<u style="left:${pos(base.v[mi])}%;width:${(pos(r.v[mi]) - pos(base.v[mi])).toFixed(1)}%"></u><s style="left:${pos(base.v[mi])}%"></s>` : ""}<i data-x="${pos(r.v[mi])}" style="left:0"></i></span><span class="mv">${fmt(r, "mean")}</span></td>
        ${rest.map((c) => `<td class="${AVG.includes(c) ? "avg" : ""}${bold(c)}" data-c="${c}">${fmt(r, c)}</td>`).join("")}</tr>`;
    };
    const body = M.groups.map((g, gi) => (g.title ? `<tr class="group"><td colspan="${cols.length + 2}">${I.esc(g.title)}</td></tr>` : `<tr class="sep"><td colspan="${cols.length + 2}"></td></tr>`) + g.rows.map(tr).join("")).join("");
    wrap.innerHTML = `<table class="tbl main reveal">
      <thead><tr><th class="l" rowspan="2">Model</th><th rowspan="2">Size</th><th class="l" rowspan="2" data-c="mean">Mean</th>
        ${span("Short", 4, "reg-short")}${span("Medium", 3, "reg-medium")}${span("Long", 3, "reg-long")}${span("Visual", 1, "")}</tr>
      <tr>${rest.map((c) => `<th data-c="${c}" class="${REGIME[c] ? "reg-" + REGIME[c] : ""}">${HEAD[c]}</th>`).join("")}</tr></thead>
      <tbody>${body}</tbody></table>`;
    const table = wrap.querySelector("table"), bars = [...table.querySelectorAll(".mb i")];
    const fill = (animate) => { table.classList.add("filled"); bars.forEach((b, i) => { b.style.transitionDelay = animate ? `${I.dur(200 + i * 35)}ms` : "0ms"; b.style.left = b.dataset.x + "%"; }); };
    I.reveal(table);

    // a column: highlight it, and explain the header
    const colCells = (c) => table.querySelectorAll(`[data-c="${c}"]`);
    table.querySelectorAll("thead th[data-c]").forEach((th) => I.interactEl(th, {
      enter(ev) {
        const c = th.dataset.c, b = B[c];
        colCells(c).forEach((n) => n.classList.add("col-on"));
        const card = b ? { title: I.esc(b.name), sub: `${b.regime}-prompt regime`, rows: [{ k: "Prompts", v: d3.format(",")(b.prompts) }, { k: "Mean prompt length", v: `${b.words} words` }, { k: "Native scale", v: I.esc(b.scale) }] }
          : c === "mean" ? { title: "Compositional mean", sub: "unweighted mean of the seven benchmarks, each normalized to 0–100" }
          : c === "db" ? { title: "Visual appeal", sub: "mean PickScore on the 200 DrawBench prompts" }
          : { title: `${REGIME[c][0].toUpperCase() + REGIME[c].slice(1)}-prompt average`, sub: "unweighted mean of the regime's benchmarks, normalized to 0–100" };
        I.tip.show(I.card(card), ev);
      },
      move(ev) { I.tip.move(ev); },
      leave() { colCells(th.dataset.c).forEach((n) => n.classList.remove("col-on")); I.tip.hide(); },
    }));
    // a row: an Imago model lights up its base model and shows both side by side
    table.querySelectorAll("tbody tr[data-name]").forEach((trEl) => {
      const r = byName[trEl.dataset.name], base = r.imago && byName[r.base];
      const partner = base ? table.querySelector(`tbody tr[data-name="${CSS.escape(r.base)}"]`) : null;
      I.interactEl(trEl, {
        enter(ev) {
          trEl.classList.add("row-on");
          if (!base) return;
          partner.classList.add("base-on");
          const line = (k, c) => ({ k, v: `${fmt(base, c)} → <b>${fmt(r, c)}</b>`, on: c === "mean" });
          I.tip.show(I.card({ title: `<i>${I.esc(r.name)}</i>`, color: "var(--blue)", sub: `${I.esc(r.base)} → after <i>Imago</i> RL`,
            rows: [line("Compositional mean", "mean"), line("Short prompts", "shortAvg"), line("Medium prompts", "mediumAvg"), line("Long prompts", "longAvg"), line("PickScore", "db")] }), ev);
        },
        move(ev) { if (base) I.tip.move(ev); },
        leave() { trEl.classList.remove("row-on"); if (partner) partner.classList.remove("base-on"); I.tip.hide(); },
      });
    });
    return { render: () => fill(false), play: () => { table.classList.remove("filled"); bars.forEach((b) => { b.style.transitionDelay = "0ms"; b.style.left = "0"; }); requestAnimationFrame(() => requestAnimationFrame(() => fill(true))); } };
  });
})();
