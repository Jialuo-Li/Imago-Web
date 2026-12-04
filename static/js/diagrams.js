/* Diagrams: the RL loop, ProbScore in one forward pass, the four rollout schemes, the DAVE block.
   They explain a mechanism rather than plot data, so they carry no paper numbers except where stated; a small
   landscape (I.scene) stands for a generated image in all of them. Each builds once when it scrolls into view. */
(function () {
  "use strict";
  const I = window.Imago;
  const PROMPT = "Two pine trees left of a lake, with the sun on the right.";

  /* ---------------------------------------------------------------- a generated image, in miniature */
  const PAL = [
    { sky: "#cfe8ff", sun: "#ffc94d", lake: "#7db8f2", land: "#bfe3b4", tree: "#2f7d57" },   // day
    { sky: "#ffd9c7", sun: "#ff8a5c", lake: "#f2a48a", land: "#f6cfa6", tree: "#8a4a3c" },   // sunset
    { sky: "#ddd3ff", sun: "#fff1b8", lake: "#a99cf0", land: "#cdbff5", tree: "#4b3a94" },   // dusk
    { sky: "#c9f1e4", sun: "#fff3a6", lake: "#6fcdb3", land: "#b6e6c9", tree: "#1f7a63" },   // mint
  ];
  const sceneBody = ({ trees = 2, side = "left", sun = "right", pal = 0, lake = "right" } = {}) => {
    const c = PAL[pal % PAL.length], tx = side === "left" ? [9, 17] : [24.5, 32.5];
    const tree = (x, h) => `<path d="M${x} ${31 - h}l4.6 ${h}h-9.2z" fill="${c.tree}"/>`;
    return `<rect width="40" height="40" fill="${c.sky}"/>` +
      (sun ? `<circle cx="${sun === "right" ? 31 : 9}" cy="9" r="4.4" fill="${c.sun}"/>` : "") +
      `<rect y="28" width="40" height="12" fill="${c.land}"/><ellipse cx="${lake === "right" ? 27.5 : 12.5}" cy="33.6" rx="10.5" ry="4.2" fill="${c.lake}"/>` +
      tx.slice(0, trees).map((x, i) => tree(x, i ? 13 : 16)).join("");
  };
  I.scene = (o, size = 40) => `<svg viewBox="0 0 40 40" width="${size}" height="${size}" aria-hidden="true">${sceneBody(o)}</svg>`;
  /* the same, placed inside another SVG, with rounded corners */
  let clips = 0;
  const sceneAt = (x, y, size, o, cls = "") => {
    const id = `sc-${++clips}`;
    return `<g class="${cls}" transform="translate(${x} ${y}) scale(${size / 40})"><clipPath id="${id}"><rect width="40" height="40" rx="6"/></clipPath><g clip-path="url(#${id})">${sceneBody(o)}</g></g>`;
  };
  /* Gaussian noise, in miniature */
  const noiseAt = (x, y, size, seed) => {
    let s = seed * 7919 + 13;
    const r = () => (s = (s * 16807) % 2147483647) / 2147483647;
    const C = ["#8f9bb3", "#c3a4e0", "#7fb7e6", "#f2b880", "#9ad0a8", "#e58d99", "#dfe4ea", "#5d6b82", "#f3d77c"];
    const n = 6, u = size / n, id = `nz-${++clips}`;
    let cells = "";
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) cells += `<rect x="${(i * u).toFixed(2)}" y="${(j * u).toFixed(2)}" width="${(u + 0.3).toFixed(2)}" height="${(u + 0.3).toFixed(2)}" fill="${C[Math.floor(r() * C.length)]}"/>`;
    return `<g transform="translate(${x} ${y})"><clipPath id="${id}"><rect width="${size}" height="${size}" rx="${size * 0.16}"/></clipPath><g clip-path="url(#${id})">${cells}</g></g>`;
  };
  const tspans = (lines, x, dy = 15) => lines.map((t, i) => `<tspan x="${x}" dy="${i ? dy : 0}">${I.esc(t)}</tspan>`).join("");
  /* run a build sequence; a newer run (Replay) cancels the older one */
  const runner = () => {
    let run = 0;
    return (steps) => {
      const me = ++run;
      return (async () => { for (const step of steps) { if (me !== run) return; await step(); } })();
    };
  };

  /* ---------------------------------------------------------------- one iteration of online RL (the paper's overview) */
  I.register("loop", (el) => {
    const mount = el.querySelector(".loop-mount");
    const cands = [{}, { sun: "left" }, { trees: 1, side: "right" }, { sun: null }];
    const scores = [["0.9", "#f6c443"], ["0.6", "#fbdc86"], ["0.3", "#fdf1cd"], ["0.5", "#fce5a3"]];
    const arrow = `<span class="sarrow"><svg viewBox="0 0 14 10"><path d="M0 5h11M7.5 1.5L11.5 5l-4 3.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg></span>`;
    const stage = (st, href, title, body, foot) => {
      const tag = href ? "a" : "div";
      return `<${tag} class="stage" data-stage="${st}"${href ? ` href="${href}"` : ""}>
        <div class="st-head">${I.icon(I.stageIcon[st])}<span>${title}</span></div>
        <div class="st-body">${body}</div>
        <div class="st-foot"><span>${foot}</span>${href ? I.icon("down") : ""}</div></${tag}>`;
    };
    mount.innerHTML = `<div class="loop">
      ${stage("corpus", "#corpus", "Training corpus", `<div class="pcards"><i></i><i></i><span>${I.esc(PROMPT)}</span></div>`, "Which prompts?")}
      ${stage("sampling", "#sampling", "Rollout sampling", `<div class="roll"><div class="mbox t2i">T2I<br>model</div>${arrow}<div class="grid2">${cands.map((c) => I.scene(c, 38)).join("")}</div></div>`, "How to sample?")}
      ${stage("reward", "#reward", "Reward signal", `<div class="score"><div class="mbox">reward<br>model</div>${arrow}<div class="grid2">${scores.map(([v, bg]) => `<b style="background:${bg}">${v}</b>`).join("")}</div></div>`, "Which reward?")}
      ${stage("fixed", null, "RL objective", `<div class="mbox obj">${I.icon("lock")}DiffusionNFT</div>`, "Fixed in this work")}
      <div class="ret"><svg><path class="rp" fill="none" stroke="#aab2bd" stroke-width="1.6" stroke-linejoin="round"/><path class="rh" fill="#aab2bd"/><text text-anchor="middle">update</text></svg></div>
    </div>`;
    const loop = mount.querySelector(".loop"), stages = [...loop.querySelectorAll(".stage")];
    const ret = loop.querySelector(".ret"), rp = ret.querySelector(".rp"), rh = ret.querySelector(".rh"), rt = ret.querySelector("text");
    const t2i = loop.querySelector(".t2i");
    /* the update arrow: from the objective back to the T2I model */
    function layout() {
      const L = loop.getBoundingClientRect(), R = ret.getBoundingClientRect();
      if (!R.height) return;
      const a = stages[3].getBoundingClientRect(), b = stages[1].getBoundingClientRect();
      const x1 = a.left + a.width / 2 - L.left, x0 = b.left + b.width / 2 - L.left, y0 = a.bottom - R.top, y = y0 + 24;
      ret.querySelector("svg").setAttribute("viewBox", `0 0 ${L.width} ${R.height}`);
      rp.setAttribute("d", `M${x1} ${y0 + 2}V${y - 8}Q${x1} ${y} ${x1 - 8} ${y}H${x0 + 8}Q${x0} ${y} ${x0} ${y - 8}V${y0 + 9}`);
      rh.setAttribute("d", `M${x0} ${y0 + 2}l5 8.5h-10z`);
      rt.setAttribute("x", (x0 + x1) / 2); rt.setAttribute("y", y + 17);
      rp.dataset.len = rp.getTotalLength();
    }
    const seq = runner();
    function show(final) {
      loop.classList.toggle("building", !final);
      loop.querySelectorAll(".in").forEach((n) => n.classList.remove("in"));
      rp.classList.toggle("flow", !!final);
      rp.style.transition = "none"; rp.style.strokeDasharray = final ? "" : rp.dataset.len || 0; rp.style.strokeDashoffset = final ? "" : rp.dataset.len || 0;
      rh.style.opacity = rt.style.opacity = final ? 1 : 0;
      t2i.classList.remove("flash");
    }
    function play() {
      layout(); show(false);
      const on = (n) => () => { n.classList.add("in"); return I.sleep(170); };
      const tiles = (k) => [...stages[k].querySelectorAll(".grid2 > *")].map(on);
      return seq([
        () => I.sleep(120), on(stages[0]), on(loop.querySelector(".pcards span")), () => I.sleep(260),
        on(stages[1]), ...tiles(1), () => I.sleep(200),
        on(stages[2]), ...tiles(2), () => I.sleep(200),
        on(stages[3]), () => I.sleep(260),
        () => { rp.getBoundingClientRect(); rp.style.transition = `stroke-dashoffset ${I.dur(900)}ms ease`; rp.style.strokeDashoffset = 0; return I.sleep(900); },
        () => { rh.style.opacity = rt.style.opacity = 1; t2i.classList.add("flash"); return I.sleep(900); },
        () => { t2i.classList.remove("flash"); loop.classList.remove("building"); rp.style.transition = "none"; rp.style.strokeDasharray = ""; rp.style.strokeDashoffset = ""; rp.classList.add("flow"); },
      ]);
    }
    return { render() { layout(); show(true); }, play, resize() { layout(); } };
  });

  /* ---------------------------------------------------------------- ProbScore: the expected rating of one forward pass */
  /* four cards in the style of the RL loop: inputs, the frozen MLLM, its distribution over the ten ratings, the reward */
  I.register("probscore", (el) => {
    const mount = el.querySelector(".diagram");
    const p = [0.0, 0.01, 0.01, 0.02, 0.04, 0.08, 0.16, 0.33, 0.27, 0.08];          // illustrative p(s), s = 1..10
    const E = p.reduce((a, v, i) => a + v * (i + 1), 0), pMax = Math.max(...p);
    const VW = 300, VH = 150, bw = 19, step = 28, bx = (VW - (10 * step - (step - bw))) / 2, by = 120, hMax = 74, X = (v) => bx + (v - 1) * step + bw / 2;
    mount.innerHTML = `<div class="ps">
      <div class="ps-card" data-k="in"><div class="ps-h">${I.icon("image")}<span>Image and prompt</span></div>
        <div class="ps-b ps-in"><span class="ps-img">${I.scene({}, 104)}</span><p class="ps-prompt">${I.esc(PROMPT)}</p></div></div>
      <div class="ps-card" data-k="mllm"><div class="ps-h">${I.icon("lock")}<span>Frozen MLLM</span></div>
        <div class="ps-b ps-mllm"><div><b>Qwen3.5-9B</b><p>“Score the alignment on a scale from 1 to 10.”</p></div></div></div>
      <div class="ps-card" data-k="dist"><div class="ps-h">${I.icon("evaluate")}<span>Next-token probability <i>p<sub>φ</sub></i>(<i>s</i>)</span></div>
        <div class="ps-b ps-dist"><svg viewBox="0 0 ${VW} ${VH}" role="img" aria-label="Probability of each rating from 1 to 10; the expected rating is ${E.toFixed(1)}">
          <line x1="${bx - 6}" x2="${bx + 10 * step - (step - bw) + 6}" y1="${by}" y2="${by}" stroke="#c8cdd4"/>
          <g class="bars">${p.map((v, i) => `<rect x="${bx + i * step}" width="${bw}" y="${by}" height="0" rx="4" fill="#f9d877" data-i="${i}" data-h="${(v / pMax * hMax).toFixed(1)}"/>`).join("")}</g>
          <g font-size="12.5" fill="#5d646e" text-anchor="middle">${p.map((_, i) => `<text x="${X(i + 1)}" y="${by + 17}">${i + 1}</text>`).join("")}</g>
          <g class="mark" transform="translate(${X(1)} 0)"><line y1="${by - hMax - 8}" y2="${by}" stroke="var(--blue-d)" stroke-width="1.7" stroke-dasharray="3.5 3"/><path d="M0 ${by + 1}l5.5 -7.5h-11z" fill="var(--blue-d)"/>
            <g class="flag" transform="translate(0 ${by - hMax - 20})"><rect x="-45" y="-12" width="90" height="22" rx="11" fill="var(--blue-l)" stroke="#b9d2fb"/><text class="fv" y="3.6" text-anchor="middle" font-size="12.5" font-weight="700" fill="var(--blue-d)">expected ${E.toFixed(1)}</text></g></g>
        </svg></div></div>
      <div class="ps-card" data-k="out"><div class="ps-h">${I.icon("reward")}<span>Reward</span></div>
        <div class="ps-b ps-out"><div><span class="ps-r"><i>r</i><sub>prob</sub></span><span class="ps-num">${(E / 10).toFixed(2)}</span><span class="ps-div">expected rating ÷ 10</span></div></div></div>
    </div>`;
    const svg = d3.select(mount).select(".ps-dist svg"), bars = svg.selectAll(".bars rect"), mark = svg.select(".mark"), flag = svg.select(".flag"), fv = svg.select(".fv"), num = mount.querySelector(".ps-num");
    const set = (v) => {
      mark.attr("transform", `translate(${X(v)} 0)`);
      flag.attr("transform", `translate(${Math.max(47, Math.min(VW - 47, X(v))) - X(v)} ${by - hMax - 20})`);
      fv.text(`expected ${v.toFixed(1)}`); num.textContent = (v / 10).toFixed(2);
    };
    // a rating: its probability and what it adds to the expected rating
    I.interact(bars, {
      enter(ev) {
        const i = +this.dataset.i, sc = i + 1;
        bars.attr("fill", function () { return +this.dataset.i === i ? "#f6c443" : "#fbe7a8"; });
        I.tip.show(I.card({ title: `Rating ${sc}`, color: "#f6c443", sub: "illustrative values", rows: [
          { k: "Probability <i>p<sub>φ</sub></i>(<i>s</i> = " + sc + ")", v: p[i].toFixed(2), bar: p[i] / pMax, color: "#f6c443" },
          { k: `Adds ${sc} × ${p[i].toFixed(2)}`, v: (sc * p[i]).toFixed(2), on: true }, { k: "Expected rating", v: E.toFixed(2) }, { k: "Reward", v: (E / 10).toFixed(2) }] }), ev);
      },
      move(ev) { I.tip.move(ev); },
      leave() { bars.attr("fill", "#f9d877"); I.tip.hide(); },
    });
    function settle(animate) {
      bars.interrupt(); mark.interrupt();
      const grow = (sel) => sel.attr("height", function () { return +this.dataset.h; }).attr("y", function () { return by - this.dataset.h; });
      mount.querySelectorAll(".ps-card").forEach((c, i) => { c.style.transitionDelay = animate ? `${I.dur(i * 160)}ms` : "0ms"; c.classList.toggle("in", true); });
      if (!animate) { grow(bars); set(E); mark.attr("opacity", 1); return; }
      mount.querySelectorAll(".ps-card").forEach((c) => c.classList.remove("in"));
      requestAnimationFrame(() => requestAnimationFrame(() => mount.querySelectorAll(".ps-card").forEach((c) => c.classList.add("in"))));
      bars.attr("height", 0).attr("y", by);
      grow(bars.transition().delay((_, i) => I.dur(700 + i * 90)).duration(I.dur(520)).ease(d3.easeCubicOut));
      set(1);
      mark.attr("opacity", 0).transition().delay(I.dur(1950)).duration(I.dur(250)).attr("opacity", 1)
        .transition().duration(I.dur(1200)).ease(d3.easeCubicInOut).tween("slide", () => (t) => set(1 + (E - 1) * t));
    }
    return { render() { settle(false); }, play() { settle(true); } };
  });

  /* ---------------------------------------------------------------- four ways to roll out a group of candidates */
  I.register("sampling", (el) => {
    const mount = el.querySelector(".diagram");
    const DOT = "#8b96a6", BLUE = "#3b82f6", AMBER = "#f2a41f";
    const SCHEMES = [
      { title: "Independent sampling", tree: false, dave: false, edge: "#d5dae1", fill: "#e6e9ed",
        out: [{}, {}, { trees: 1 }, { sun: null }] },
      { title: "Tree sampling", tree: true, dave: false, edge: "#a9d2fb", fill: "#c7e3ff",
        out: [{}, { sun: null }, {}, { trees: 1 }] },
      { title: "Diverse sampling", tree: false, dave: true, edge: "#f3d587", fill: "#ffe6a6",
        out: [{ pal: 1 }, { pal: 3, side: "right", lake: "left", sun: "left" }, { pal: 2, trees: 1, sun: "left" }, { pal: 0, side: "right", lake: "left" }] },
      { title: "Tree + diverse", tree: true, dave: true, edge: "#bcd3f0", fill: "url(#sm-both)",
        out: [{ pal: 1 }, { pal: 1, side: "right", lake: "left" }, { pal: 1, trees: 1, sun: "left" }, { pal: 1, sun: "left" }] },
    ];
    const G = 4, T = 6, M = 3;                                   // candidates, denoising steps, shared steps (as drawn)
    let svg;
    function draw() {
      const narrow = mount.clientWidth < 620, cols = narrow ? 2 : 4;
      const pw = 205, ph = 204, gx = 20, gy = 44, top = 30;
      const W = cols * pw + (cols - 1) * gx, H = top + (4 / cols) * (ph + gy) - 8;
      const mark = (x, y, k, dave, color) => (dave
        ? `<path class="mk" data-k="${k}" transform="translate(${x} ${y})" d="M0 -5.6L5.6 0 0 5.6 -5.6 0z" fill="${AMBER}"/>`
        : `<circle class="mk" data-k="${k}" cx="${x}" cy="${y}" r="3.7" fill="${color}"/>`);
      const panel = (S, i) => {
        const x0 = (i % cols) * (pw + gx), y0 = top + Math.floor(i / cols) * (ph + gy);
        const rows = [0, 1, 2, 3].map((r) => y0 + 62 + r * 38), yc = (rows[1] + rows[2]) / 2;
        const xs = [0, 1, 2, 3, 4, 5].map((k) => x0 + 52 + k * 20.6), tileX = x0 + pw - 40, line = S.tree ? BLUE : "#c3cad3";
        let g = `<rect x="${x0 + 0.75}" y="${y0 + 0.75}" width="${pw - 1.5}" height="${ph - 1.5}" rx="14" fill="#fff" stroke="${S.edge}" stroke-width="1.5"/>
          <rect x="${x0 + 12}" y="${y0 + 11}" width="${pw - 24}" height="25" rx="12.5" fill="${S.fill}"/>
          <text x="${x0 + pw / 2}" y="${y0 + 28.5}" text-anchor="middle" font-size="14" font-weight="700" fill="#17191c">${S.title}</text>`;
        if (S.tree) {
          const pre = [0, 1, 2].map((k) => x0 + 51 + k * 16.5), suf = [0, 1, 2].map((k) => x0 + 121 + k * 16.5), fork = pre[M - 1] + 9;
          g += noiseAt(x0 + 12, yc - 13, 26, 3 + i) +
            `<path d="M${x0 + 40} ${yc}H${fork}" stroke="${line}" stroke-width="3.2" stroke-linecap="round" opacity=".5"/>` +
            `<text x="${(x0 + 40 + fork) / 2}" y="${yc + 20}" text-anchor="middle" font-size="11.5" fill="#5d646e">shared prefix</text>`;
          for (let k = 0; k < M; k++) g += mark(pre[k], yc, k, S.dave, BLUE);
          rows.forEach((y, r) => {
            g += `<path d="M${fork} ${yc}C${fork + 15} ${yc} ${suf[0] - 21} ${y} ${suf[0] - 7} ${y}H${tileX - 6}" fill="none" stroke="${line}" stroke-width="1.6" opacity=".5"/>`;
            for (let k = M; k < T; k++) g += mark(suf[k - M], y, k, false, BLUE);
            g += sceneAt(tileX, y - 14, 28, S.out[r], "res");
          });
        } else {
          rows.forEach((y, r) => {
            g += noiseAt(x0 + 12, y - 12, 24, 11 + i * 5 + r) + `<path d="M${x0 + 41} ${y}H${tileX - 6}" stroke="${line}" stroke-width="1.6"/>`;
            for (let k = 0; k < T; k++) g += mark(xs[k], y, k, S.dave && k < M, DOT);
            g += sceneAt(tileX, y - 14, 28, S.out[r], "res");
          });
        }
        const n = S.tree ? G * T - (G - 1) * M : G * T;
        g += `<text class="cnt" data-total="${n}" data-tree="${S.tree ? 1 : 0}" x="${x0 + pw / 2}" y="${y0 + ph + 20}" text-anchor="middle" font-size="13.5" fill="#5d646e"><tspan class="num" font-weight="700" fill="#17191c">${n}</tspan> denoising steps</text>`;
        return `<g class="scheme">${g}</g>`;
      };
      mount.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Independent sampling denoises each candidate separately; tree sampling shares a prefix and then branches; diverse sampling perturbs early steps; the two combine.">
        <defs><linearGradient id="sm-both" x1="0" x2="1"><stop offset="0" stop-color="#c7e3ff"/><stop offset="1" stop-color="#ffe6a6"/></linearGradient></defs>
        <g font-size="13.5" fill="#33383f"><circle cx="${W / 2 - 150}" cy="11" r="3.7" fill="${DOT}"/><text x="${W / 2 - 140}" y="15.5">denoising step</text>
          <path transform="translate(${W / 2 + 22} 11)" d="M0 -5.6L5.6 0 0 5.6 -5.6 0z" fill="${AMBER}"/><text x="${W / 2 + 33}" y="15.5">perturbed step</text></g>
        ${SCHEMES.map(panel).join("")}</svg>`;
      svg = d3.select(mount).select("svg");
    }
    /* one scheme steps through its denoising steps; a newer run of the same scheme cancels the older one */
    const runs = SCHEMES.map(() => 0);
    async function runOne(i, lead) {
      const me = ++runs[i], g = svg.selectAll(".scheme").filter((d, j) => j === i), mk = g.selectAll(".mk"), res = g.selectAll(".res"), cnt = g.select(".cnt"), tree = cnt.attr("data-tree") === "1";
      mk.interrupt().attr("opacity", 0.16); res.interrupt().attr("opacity", 0); cnt.select(".num").text("0");
      await I.sleep(lead);
      for (let k = 0; k < T; k++) {
        if (me !== runs[i]) return;
        mk.filter(function () { return +this.dataset.k === k; }).transition().duration(I.dur(260)).attr("opacity", 1);
        cnt.select(".num").text(tree ? (k < M ? k + 1 : M + G * (k - M + 1)) : G * (k + 1));
        await I.sleep(430);
      }
      if (me !== runs[i]) return;
      res.transition().delay((_, j) => I.dur(j * 70)).duration(I.dur(420)).attr("opacity", 1);
    }
    function bind() {
      const all = svg.selectAll(".scheme").style("cursor", "pointer");
      all.each(function (d, i) {
        I.interact(d3.select(this), {
          enter() { all.transition().duration(I.uiDur(200)).attr("opacity", (q, j) => (j === i ? 1 : 0.3)); runOne(i, 60); },
          leave() { all.transition().duration(I.uiDur(200)).attr("opacity", 1); },
        });
      });
    }
    return { render() { draw(); bind(); }, play() { draw(); bind(); SCHEMES.forEach((_, i) => runOne(i, 350)); } };
  });

  /* ---------------------------------------------------------------- DAVE: scale the token mean down, keep the residual */
  I.register("daveBlock", (el) => {
    const mount = el.querySelector(".diagram");
    const res = [14, -18, 24, -6, 20, -22, 8, -12], MEAN = 110, S0 = 0.4, bw = 16, gap = 7, base = 262, YEL = "#f6c443", BLU = "#6aa5f5";
    const span = res.length * (bw + gap) - gap, W = 480, H = 318, xa = 26, xb = W - 26 - span;
    let cur = S0;
    const group = (x0, cls) => res.map((r, i) => `<g class="tok ${cls}" data-i="${i}" data-r="${r}" transform="translate(${x0 + i * (bw + gap)} 0)">
        <rect class="hit" x="-3" y="${base - MEAN - 34}" width="${bw + 6}" height="${MEAN + 40}" fill="transparent"/>
        <rect class="m" width="${bw}" rx="3" fill="${YEL}"/><rect class="r" width="${bw}" rx="3" fill="${r > 0 ? BLU : "none"}" stroke="${BLU}" stroke-width="${r > 0 ? 0 : 1.4}" stroke-dasharray="${r > 0 ? "none" : "2.5 2"}" height="${Math.abs(r)}"/></g>`).join("");
    mount.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="DAVE scales the mean of the image tokens down by a factor s and keeps each token's residual">
        <g font-size="13" fill="#33383f"><rect x="${xa}" y="6" width="12" height="12" rx="3" fill="${YEL}"/><text x="${xa + 18}" y="16.5">token mean <tspan font-style="italic">h̄</tspan></text>
          <rect x="${xa + 132}" y="6" width="12" height="12" rx="3" fill="${BLU}"/><text x="${xa + 150}" y="16.5">per-token residual <tspan font-style="italic">h</tspan> − <tspan font-style="italic">h̄</tspan></text></g>
        <line x1="${xa - 8}" x2="${xa + span + 8}" y1="${base}" y2="${base}" stroke="#c8cdd4"/><line x1="${xb - 8}" x2="${xb + span + 8}" y1="${base}" y2="${base}" stroke="#c8cdd4"/>
        ${group(xa, "a")}${group(xb, "b")}
        <line class="la" x1="${xa - 8}" x2="${xa + span + 8}" stroke="#c99a1b" stroke-width="1.5" stroke-dasharray="4 3"/>
        <line class="lb" x1="${xb - 8}" x2="${xb + span + 8}" stroke="#c99a1b" stroke-width="1.5" stroke-dasharray="4 3"/>
        <path d="M${xa + span + 22} ${base - 70}H${xb - 26}M${xb - 31} ${base - 74.5}l6 4.5-6 4.5" fill="none" stroke="#9aa4b1" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>
        <text x="${(xa + span + xb) / 2}" y="${base - 80}" text-anchor="middle" font-size="15" fill="#8a6100"><tspan font-style="italic">h̄</tspan> × <tspan font-style="italic">s</tspan></text>
        <text class="sv" x="${(xa + span + xb) / 2}" y="${base - 50}" text-anchor="middle" font-size="13" font-weight="700" fill="#8a6100"></text>
        <g font-size="13.5" fill="#5d646e" text-anchor="middle"><text x="${xa + span / 2}" y="${base + 22}">image tokens <tspan font-style="italic">h</tspan></text><text x="${xb + span / 2}" y="${base + 22}">after DAVE, <tspan font-style="italic">h′</tspan></text>
          <text x="${W / 2}" y="${base + 46}" fill="#8c939c" font-size="12.5">one early rollout step, inside one transformer block</text></g></svg>
      <div class="ctl"><label for="dave-s">scale <i>s</i></label><input id="dave-s" type="range" min="0" max="1" step="0.05" value="${S0}"><output>${S0.toFixed(2)}</output></div>`;
    const svg = d3.select(mount).select("svg"), input = mount.querySelector("input"), out = mount.querySelector("output"), toks = svg.selectAll(".tok");
    const place = (sel, mean, ms) => sel.each(function () {
      const r = +this.dataset.r, g = d3.select(this), body = Math.max(0, mean + Math.min(r, 0));
      (ms ? g.select(".m").transition().duration(ms).ease(d3.easeCubicInOut) : g.select(".m").interrupt()).attr("y", base - body).attr("height", body);
      (ms ? g.select(".r").transition().duration(ms).ease(d3.easeCubicInOut) : g.select(".r").interrupt()).attr("y", r > 0 ? base - mean - r : base - mean);
    });
    const line = (sel, mean, ms) => (ms ? sel.transition().duration(ms).ease(d3.easeCubicInOut) : sel.interrupt()).attr("y1", base - mean).attr("y2", base - mean);
    function set(v, ms) {
      cur = v;
      place(svg.selectAll(".tok.b"), MEAN * v, ms); line(svg.select(".lb"), MEAN * v, ms);
      svg.select(".sv").text(`s = ${v.toFixed(2)}`); out.textContent = v.toFixed(2); input.value = v;
    }
    place(svg.selectAll(".tok.a"), MEAN, 0); line(svg.select(".la"), MEAN, 0);
    input.addEventListener("input", () => set(+input.value, 0));
    // a token: the same token before and after, with its mean and residual
    I.interact(toks, {
      enter(ev) {
        const i = +this.dataset.i, r = +this.dataset.r, u = (v) => (v / 100).toFixed(2).replace("-", "−");
        toks.attr("opacity", function () { return +this.dataset.i === i ? 1 : 0.3; });
        I.tip.show(I.card({ title: `Image token ${i + 1}`, sub: "illustrative values", rows: [
          { k: "Token mean <i>h̄</i>", v: u(MEAN), color: YEL }, { k: "Residual <i>h</i> − <i>h̄</i>", v: (r > 0 ? "+" : "") + u(r), color: BLU },
          { k: "Before, <i>h</i>", v: u(MEAN + r) }, { k: `After, <i>s</i> = ${cur.toFixed(2)}`, v: u(MEAN * cur + r), on: true }] }), ev);
      },
      move(ev) { I.tip.move(ev); },
      leave() { toks.attr("opacity", 1); I.tip.hide(); },
    });
    return { render() { set(cur, 0); }, play() { set(1, 0); setTimeout(() => set(S0, I.dur(1300)), I.dur(700)); } };
  });
})();
