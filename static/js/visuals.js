/* Image figures: the paper's qualitative figures (rendered from its PDFs by scripts/build.py), the prompt designs,
   and the recipe summary. Every figure shows all of its content at once; a click only enlarges it. */
(function () {
  "use strict";
  const I = window.Imago, P = I.P || {};
  const segHtml = (segs, cls) => segs.map((s) => (s.k ? `<span class="${cls(s.k)}">${I.esc(s.t)}</span>` : I.esc(s.t))).join("");
  const zoomBadge = () => `<span class="zoom-badge" aria-hidden="true">${I.icon("zoom")}</span>`;

  /* ---------------------------------------------------------------- a figure of the paper, as an image */
  const shot = (q, alt) => `<a class="qual fade-in" href="${q.full || q.src}" style="aspect-ratio:${q.w}/${q.h}">
      <img src="${q.src}" width="${q.w}" height="${q.h}" alt="${I.esc(alt)}" loading="lazy" decoding="async">${zoomBadge()}</a>`;
  const enlarge = (a, title) => a.addEventListener("click", (e) => {
    e.preventDefault();
    I.lightbox.open({ title, items: [{ src: a.getAttribute("href"), alt: a.querySelector("img").alt }], single: true });
  });
  I.register("qual", (el) => {
    const q = (P.qual || {})[el.dataset.key];
    if (!q) return {};
    const title = el.querySelector(".fig-title") ? el.querySelector(".fig-title").innerHTML : (el.querySelector("figcaption b") || {}).innerHTML || "";
    const mount = el.querySelector(".qual-mount");
    mount.innerHTML = shot(q, mount.closest("figure").querySelector("figcaption").textContent.trim());
    enlarge(mount.querySelector(".qual"), title);
    mount.querySelectorAll(".fade-in").forEach((n) => I.reveal(n));
    return {};
  });
  /* several figures of the paper side by side: data-keys="a,b,..." data-labels="x|y|..." */
  I.register("qualGrid", (el) => {
    const keys = el.dataset.keys.split(","), labels = (el.dataset.labels || "").split("|");
    const mount = el.querySelector(".qual-mount");
    mount.classList.add("qual-grid");
    mount.innerHTML = keys.map((k, i) => {
      const q = (P.qual || {})[k];
      if (!q) return "";
      const [ours, base] = (labels[i] || "").split(" · ");
      return `<div class="cell"><p class="lab"><b>${I.esc(ours || "")}</b>${base ? ` and ${I.esc(base)}` : ""}</p>${shot(q, labels[i] || k)}</div>`;
    }).join("");
    mount.querySelectorAll(".qual").forEach((a, i) => {
      a.style.transitionDelay = `${I.dur(i * 90)}ms`;
      enlarge(a, I.esc(labels[i] || ""));
      I.reveal(a);
    });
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
