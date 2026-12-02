/* Image figures: the qualitative galleries, the prompt designs and the recipe summary. Every figure shows all of its
   content at once; a click only enlarges. */
(function () {
  "use strict";
  const I = window.Imago, P = I.P || {};
  const segHtml = (segs, cls) => segs.map((s) => (s.k ? `<span class="${cls(s.k)}">${I.esc(s.t)}</span>` : I.esc(s.t))).join("");
  const zoomBadge = () => `<span class="zoom-badge" aria-hidden="true">${I.icon("zoom")}</span>`;

  /* ---------------------------------------------------------------- qualitative galleries
     Every picture of the paper's qualitative figures is its own image (scripts/build.py); labels, prompts and red
     boxes are drawn here. Everything is visible at once; a click enlarges one pair or one group. */
  const G = P.gallery || {};
  const segs = (prompt) => (prompt || []).map((q) => (q.hl ? `<b>${I.esc(q.t)}</b>` : I.esc(q.t))).join("");
  const plain = (prompt) => (prompt || []).map((q) => q.t).join("");
  const name = (label, role) => (role === "ours" ? `<i>${I.esc(label)}</i>` : I.esc(label));
  const pill = (t) => (t.label ? `<span class="lab${t.role === "ours" || t.verdict === "good" ? " ours" : ""}">${name(t.label, t.role)}</span>` : "");
  const badge = (t) => (t.verdict ? `<span class="verdict ${t.verdict}" aria-label="${t.verdict === "good" ? "follows the prompt" : "departs from the prompt"}">${I.icon(t.verdict === "good" ? "check" : "close")}</span>` : "");
  const boxes = (t) => (t.boxes || []).filter(([, , w, h]) => w < 0.95 || h < 0.95).map(([x, y, w, h]) => `<i class="rbox" style="left:${(x * 100).toFixed(2)}%;top:${(y * 100).toFixed(2)}%;width:${(w * 100).toFixed(2)}%;height:${(h * 100).toFixed(2)}%"></i>`).join("");
  const img = (t, alt) => `<img src="${t.src}" width="${t.w}" height="${t.h}" alt="${I.esc(alt)}" loading="lazy" decoding="async">`;
  const item = (t) => ({ src: t.full || t.src, thumb: t.src, cap: name(t.label, t.role), alt: t.label, boxes: (t.boxes || []).filter(([, , w, h]) => w < 0.95 || h < 0.95), tone: t.verdict || "" });
  const openPair = (pr, title) => I.lightbox.open({ title, items: [item(pr.base), item(pr.ours)], note: segs(pr.prompt) });

  /* a mosaic laid out as in the paper: tiles at their places in the figure, a chevron between the two tiles of a pair */
  function mosaic(pairs, aspect, title) {
    const el = document.createElement("div");
    el.className = "mosaic";
    el.style.aspectRatio = aspect;
    const pos = (r) => `left:${(r[0] * 100).toFixed(3)}%;top:${(r[1] * 100).toFixed(3)}%;width:${(r[2] * 100).toFixed(3)}%;height:${(r[3] * 100).toFixed(3)}%`;
    el.innerHTML = pairs.map((pr, i) => {
      const a = pr.base.rect, b = pr.ours.rect, down = Math.abs(a[0] - b[0]) < 0.01;
      const cx = (a[0] + a[2] / 2 + b[0] + b[2] / 2) / 2, cy = (a[1] + a[3] / 2 + b[1] + b[3] / 2) / 2;
      return [pr.base, pr.ours].map((t) => `<a class="tile" data-p="${i}" href="${t.full || t.src}" style="${pos(t.rect)};transition-delay:${I.dur(i * 70)}ms">${img(t, t.label)}${pill(t)}</a>`).join("") +
        `<span class="chev${down ? " down" : ""}" data-p="${i}" style="left:${(cx * 100).toFixed(3)}%;top:${(cy * 100).toFixed(3)}%">${I.icon("arrowr")}</span>`;
    }).join("");
    el.querySelectorAll(".tile").forEach((t) => {
      const i = +t.dataset.p;
      t.addEventListener("click", (e) => { e.preventDefault(); openPair(pairs[i], title); });
      I.interactEl(t, {
        enter() { el.classList.add("pairing"); el.querySelectorAll(`[data-p="${i}"]`).forEach((n) => n.classList.add("pair-on")); },
        leave() { el.classList.remove("pairing"); el.querySelectorAll(".pair-on").forEach((n) => n.classList.remove("pair-on")); },
      });
    });
    I.reveal(el);                                   // the whole mosaic appears together, tile after tile
    return el;
  }
  I.register("mosaic", (el) => {
    const D = G[el.dataset.key];
    if (!D) return {};
    const title = (el.querySelector("figcaption b") || {}).innerHTML || "";
    el.querySelector(".gal-mount").appendChild(mosaic(D.pairs, D.aspect, title));
    return {};
  });
  /* the visual-appeal mosaics of the four models, two per row */
  I.register("appealGrid", (el) => {
    const mount = el.querySelector(".gal-mount"), A = G.appeal;
    if (!A) return {};
    mount.classList.add("appeal-grid");
    Object.keys(A).forEach((k) => {
      const D = A[k], cell = document.createElement("div");
      cell.className = "cell";
      cell.innerHTML = `<p class="lab-line">${I.esc(D.base)}${I.icon("arrowr")}<b><i>${I.esc(D.model)}</i></b></p>`;
      cell.appendChild(mosaic(D.pairs, D.aspect, `<i>${I.esc(D.model)}</i> and ${I.esc(D.base)}`));
      mount.appendChild(cell);
    });
    return {};
  });

  /* a base / Imago pair with its prompt */
  const pairCard = (pr, big) => `<figure class="pcard${big ? " big" : ""}"><a class="imgs" href="${pr.ours.full || pr.ours.src}">
      ${[pr.base, pr.ours].map((t) => `<span class="gtile">${img(t, `${t.label}: ${plain(pr.prompt)}`)}${boxes(t)}${pill(t)}${badge(t)}</span>`).join("")}
      <span class="chev">${I.icon("arrowr")}</span></a>
      ${pr.prompt && pr.prompt.length ? `<figcaption class="prompt">${segs(pr.prompt)}</figcaption>` : ""}</figure>`;
  /* groups of three pairs (one large, two small), as the paper arranges them: prompt-length regimes, error types */
  I.register("pairGroups", (el) => {
    const D = G[el.dataset.key];
    if (!D) return {};
    const mount = el.querySelector(".gal-mount"), REG = { short: "var(--short)", medium: "var(--medium)", long: "var(--long)" };
    const TINT = ["var(--c-sampling)", "var(--c-reward)", "var(--c-eval)", "var(--c-recipe)"];
    mount.innerHTML = D.groups.map((g, gi) => {
      const head = g.regime ? `<span class="chip" style="color:${REG[g.regime]};background:color-mix(in srgb, ${REG[g.regime]} 13%, #fff)">${I.esc(g.title)} prompts</span><span class="sub">${I.esc(g.bench)}</span>`
        : `<span class="chip num" style="background:${TINT[gi % TINT.length]}">${I.esc(g.n)}</span><span class="ttl">${I.esc(g.title)}</span>`;
      const [first, ...rest] = g.pairs;
      return `<div class="pgroup fade-in"><p class="pgroup-head">${head}</p><div class="pgrid">${pairCard(first, true)}<div class="side">${rest.map((p) => pairCard(p, false)).join("")}</div></div></div>`;
    }).join("");
    const all = D.groups.flatMap((g) => g.pairs.map((p) => ({ p, title: g.regime ? `${I.esc(g.title)} prompts · ${I.esc(g.bench)}` : I.esc(g.title) })));
    mount.querySelectorAll(".pcard .imgs").forEach((a, i) => a.addEventListener("click", (e) => { e.preventDefault(); openPair(all[i].p, all[i].title); }));
    mount.querySelectorAll(".fade-in").forEach((n) => I.reveal(n));
    return {};
  });
  /* the same prompt after RL with each reward: one row per prompt, one column per reward */
  I.register("rewardGrid", (el) => {
    const D = G.reward;
    if (!D) return {};
    const mount = el.querySelector(".gal-mount"), cols = D.columns[0].groups[0].tiles.map((t) => t.label);
    const TINT = ["var(--c-sampling)", "var(--c-reward)"];
    const head = `<div class="rrow rhead">${cols.map((c) => `<span class="${c === "ProbScore" ? "ours" : c === "HPSv3" ? "bad" : ""}">${I.esc(c)}</span>`).join("")}</div>`;
    mount.innerHTML = D.columns.map((c, ci) => `<div class="rsec fade-in"><p class="pgroup-head"><span class="chip" style="background:${TINT[ci % 2]}">${I.esc(c.title)}</span></p>${head}` +
      c.groups.map((g) => `<div class="rgroup"><a class="rrow" href="${g.tiles[g.tiles.length - 1].full || ""}">${g.tiles.map((t) => `<span class="gtile${t.verdict ? " " + t.verdict : ""}">${img(t, `${t.label}: ${plain(g.prompt)}`)}${boxes(t)}${badge(t)}</span>`).join("")}</a>
        <p class="prompt"><span class="mtag">${I.esc(g.model)}</span>${segs(g.prompt)}</p></div>`).join("") + `</div>`).join("");
    const groups = D.columns.flatMap((c) => c.groups.map((g) => ({ g, title: I.esc(c.title) })));
    mount.querySelectorAll(".rgroup .rrow").forEach((a, i) => a.addEventListener("click", (e) => {
      e.preventDefault();
      const tile = e.target.closest(".gtile"), k = tile ? [...a.querySelectorAll(".gtile")].indexOf(tile) : groups[i].g.tiles.length - 1;
      I.lightbox.open({ title: `${groups[i].title} · ${I.esc(groups[i].g.model)}`, items: groups[i].g.tiles.map(item), note: segs(groups[i].g.prompt), index: Math.max(0, k) });
    }));
    mount.querySelectorAll(".fade-in").forEach((n) => I.reveal(n));
    return {};
  });

  /* ---------------------------------------------------------------- prompt designs (seed and four expansions) */
  const Q = { designs: Array.isArray(P.designs) ? P.designs : (P.designs || {}).designs };
  if (Q.designs) {
    I.register("designs", (el) => {
      const mount = el.querySelector(".designs-mount");
      const D = Object.fromEntries(Q.designs.map((d) => [d.key, d]));
      const TAG = { balanced: "<i>Imago</i>-Long" };
      const card = (d, i) => `<div class="dcard fade-in" style="transition-delay:${I.dur(180 + i * 110)}ms">
          <img src="${d.img}" alt="${d.name} prompt, visualized" loading="lazy" decoding="async">
          <div><div class="dc-name">${d.name}${TAG[d.key] ? `<span class="dc-tag">${TAG[d.key]}</span>` : ""}</div>
          <p class="dc-text">${segHtml(d.segments, (k) => `chip ${k}`)}</p></div></div>`;
      mount.innerHTML = `
        <div class="seed-row fade-in">
          <img src="${D.seed.img}" alt="Seed prompt, visualized" loading="lazy" decoding="async">
          <div><div class="dc-name">Seed prompt<span class="dc-tag"><i>Imago</i>-Short</span></div>
          <p class="dc-text seed-text">“${I.esc(D.seed.segments.map((s) => s.t).join(""))}”</p>
          <p class="seed-note">Qwen3.5-27B expands it into four prompts of about 200 words, one per design:</p></div>
        </div>
        <div class="sg-key" aria-hidden="true"><span class="chip entity">entities</span><span class="chip attribute">attributes</span><span class="chip relation">relations</span></div>
        <div class="dgrid paint">${["balanced", "entity", "attribute", "relation"].map((k, i) => card(D[k], i)).join("")}</div>`;
      const grid = mount.querySelector(".dgrid");
      // highlights paint in, card by card, once the cards are in view; hover focus is immediate afterwards
      let paintMs = 0;
      grid.querySelectorAll(".dcard").forEach((c, ci) => c.querySelectorAll(".chip").forEach((ch, k) => {
        const ms = 450 + ci * 160 + k * 45;
        paintMs = Math.max(paintMs, ms + 350);
        ch.style.transitionDelay = `${I.dur(ms)}ms`;
      }));
      mount.querySelectorAll(".fade-in").forEach((n) => I.reveal(n));
      // hovering a key entry, or any highlighted phrase, isolates that primitive in every card
      const kindOf = (n) => ["entity", "attribute", "relation"].find((x) => n.classList.contains(x));
      const keyChip = (kind) => mount.querySelector(`.sg-key .chip.${kind}`);
      mount.querySelectorAll(".sg-key .chip, .dgrid .chip").forEach((k) => {
        const kind = kindOf(k);
        I.interactEl(k, {
          enter() { grid.classList.add("focus-" + kind); keyChip(kind).classList.add("on"); },
          leave() { grid.classList.remove("focus-" + kind); keyChip(kind).classList.remove("on"); },
        });
      });
      const paint = () => { grid.classList.remove("paint"); setTimeout(() => grid.classList.add("painted"), I.dur(paintMs)); };
      if (I.reduced) paint();

      // the corpus numbers count up once
      const nums = el.querySelectorAll(".pipe-step .n[data-count]");
      const count = () => nums.forEach((n, i) => {
        const end = +n.dataset.count, suf = n.dataset.suffix || "";
        if (I.reduced) return;
        const t0 = performance.now() + I.dur(i * 220), ms = I.dur(900);
        const tick = (t) => {
          const p = Math.min(1, Math.max(0, (t - t0) / ms)), e = 1 - Math.pow(1 - p, 3);
          n.textContent = Math.round(end * e) + suf;
          if (p < 1) requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      });
      return { play: () => { count(); setTimeout(paint, 50); } };
    });

  }

  /* ---------------------------------------------------------------- the recipe: one ingredient per stage, four models */
  const recipe = document.getElementById("recipe");
  if (recipe) {
    const ING = [
      ["reward", "Reward", "ProbScore", "zero-shot, Qwen3.5-9B"],
      ["corpus", "Corpus", "<i>Imago</i>-Short → <i>Imago</i>-Long", "two-stage curriculum"],
      ["sampling", "Rollout", "Tree sampling + DAVE", "with NormReg"],
      ["fixed", "Objective", "DiffusionNFT", "full-parameter, no CFG or KL"],
    ];
    const models = (P.recipe || []).map((r) => `<div class="mdl"><span>${I.esc(r.base)}</span>${I.icon("arrowr")}<b>${I.esc(r.model)}</b></div>`).join("");
    recipe.innerHTML = ING.map(([st, k, v, sub]) => `<div class="ing" data-stage="${st}"><div class="k">${I.icon(I.stageIcon[st])}${k}</div><div class="v">${v}<small>${sub}</small></div></div>`).join("") +
      (models ? `<div class="models">${models}</div>` : "");
  }
})();
