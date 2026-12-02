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
      const len = rp.getTotalLength();
      rp.style.strokeDasharray = len; rp.dataset.len = len;
    }
    const seq = runner();
    function show(final) {
      loop.classList.toggle("building", !final);
      loop.querySelectorAll(".in").forEach((n) => n.classList.remove("in"));
      rp.style.transition = "none"; rp.style.strokeDashoffset = final ? 0 : rp.dataset.len || 0;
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
        () => { rp.style.transition = `stroke-dashoffset ${I.dur(900)}ms ease`; rp.style.strokeDashoffset = 0; return I.sleep(900); },
        () => { rh.style.opacity = rt.style.opacity = 1; t2i.classList.add("flash"); return I.sleep(900); },
        () => { t2i.classList.remove("flash"); loop.classList.remove("building"); },
      ]);
    }
    return { render() { layout(); show(true); }, play, resize() { layout(); } };
  });

  /* ---------------------------------------------------------------- ProbScore: the expected rating of one forward pass */
  /* four panels of equal height on one line: inputs, the frozen MLLM, its distribution over the ten ratings, the reward */
  I.register("probscore", (el) => {
    const mount = el.querySelector(".diagram");
    const p = [0.0, 0.01, 0.01, 0.02, 0.04, 0.08, 0.16, 0.33, 0.27, 0.08];          // illustrative p(s), s = 1..10
    const E = p.reduce((a, v, i) => a + v * (i + 1), 0), pMax = Math.max(...p);
    let svg, bars, mark, flag, num, geo;
    const panel = (x, y, w, h, fill, stroke) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="14" fill="${fill}" stroke="${stroke}" stroke-width="1.3"/>`;
    const cap = (x, y, t, anchor = "start") => `<text x="${x}" y="${y}" text-anchor="${anchor}" font-size="11.5" letter-spacing=".1em" fill="#8c939c">${t}</text>`;
    const arrow = (x0, y0, x1, y1) => {
      const dx = x1 - x0, dy = y1 - y0, L = Math.hypot(dx, dy), ux = dx / L, uy = dy / L, hx = x1 - ux * 7, hy = y1 - uy * 7;
      return `<path d="M${x0} ${y0}L${x1 - ux * 2} ${y1 - uy * 2}M${hx - uy * 4.5} ${hy + ux * 4.5}L${x1} ${y1}L${hx + uy * 4.5} ${hy - ux * 4.5}" fill="none" stroke="#9aa4b1" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>`;
    };
    function draw() {
      const N = mount.clientWidth < 620, W = N ? 420 : 880, PH = 152;
      // panel boxes [x, y, w, h]: inputs, model, distribution, reward
      const A = N ? [0, 0, 420, 112] : [0, 14, 262, PH], B = N ? [110, 144, 200, 84] : [300, 14, 138, PH];
      const C = N ? [0, 260, 420, 168] : [476, 14, 262, PH], Dp = N ? [110, 460, 200, 92] : [776, 14, 104, PH];
      const H = N ? 554 : 180, mid = (r) => r[1] + r[3] / 2, cx = (r) => r[0] + r[2] / 2;
      const bw = N ? 26 : 16, gap = N ? 10 : 7.5, step = bw + gap, bx = C[0] + (C[2] - (10 * step - gap)) / 2, by = C[1] + C[3] - 30, hMax = C[3] - 98;
      const X = (v) => bx + (v - 1) * step + bw / 2;
      geo = { X, by, hMax };
      const tile = N ? 80 : 86, tx = A[0] + 16, ty = mid(A) - tile / 2 + 6, px = tx + tile + 16, pw = A[0] + A[2] - px - 14;
      const lines = N ? ["Two pine trees left of a lake,", "with the sun on the right."] : ["Two pine trees", "left of a lake,", "with the sun", "on the right."];
      mount.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="ProbScore: a frozen MLLM rates how well an image matches its prompt from 1 to 10; the reward is the expected rating under its next-token distribution, divided by ten">
        ${panel(...A, "#fafbfc", "#e3e6ea")}
        ${cap(tx, A[1] + 20, "IMAGE <tspan font-style='italic' letter-spacing='0'>x</tspan>")}${cap(px, A[1] + 20, "PROMPT <tspan font-style='italic' letter-spacing='0'>c</tspan>")}
        ${sceneAt(tx, ty, tile, {})}
        <text y="${mid(A) + 6 - (lines.length - 1) * 9.5 + 5}" font-family="var(--serif)" font-style="italic" font-size="15.5" fill="#33383f">${tspans(lines, px, 19)}</text>
        ${N ? arrow(cx(A), A[1] + A[3] + 6, cx(B), B[1] - 6) : arrow(A[0] + A[2] + 8, mid(A), B[0] - 8, mid(B))}
        ${panel(...B, "var(--c-reward-bg)", "#ecd17f")}
        ${cap(cx(B), B[1] + 20, "FROZEN MLLM", "middle")}
        <text x="${cx(B)}" y="${mid(B) + 8}" text-anchor="middle" font-size="16.5" font-weight="700" fill="#17191c">Qwen3.5-9B</text>
        <text x="${cx(B)}" y="${mid(B) + 29}" text-anchor="middle" font-size="12.5" fill="#8a6100">rates alignment 1–10</text>
        ${N ? arrow(cx(B), B[1] + B[3] + 6, cx(C), C[1] - 6) : arrow(B[0] + B[2] + 8, mid(B), C[0] - 8, mid(C))}
        ${panel(...C, "#fafbfc", "#e3e6ea")}
        ${cap(C[0] + 16, C[1] + 20, "NEXT-TOKEN PROBABILITY <tspan font-style='italic' letter-spacing='0'>p</tspan><tspan font-size='9' dy='3' letter-spacing='0'>θ</tspan><tspan dy='-3' letter-spacing='0'>(</tspan><tspan font-style='italic' letter-spacing='0'>s</tspan><tspan letter-spacing='0'>)</tspan>")}
        <line x1="${bx - 6}" x2="${bx + 10 * step - gap + 6}" y1="${by}" y2="${by}" stroke="#c8cdd4"/>
        <g class="bars">${p.map((v, i) => `<rect x="${bx + i * step}" width="${bw}" y="${by}" height="0" rx="3.5" fill="#f9d877" data-h="${(v / pMax * hMax).toFixed(1)}"/>`).join("")}</g>
        <g font-size="12" fill="#5d646e" text-anchor="middle">${p.map((_, i) => `<text x="${X(i + 1)}" y="${by + 16}">${i + 1}</text>`).join("")}</g>
        <g class="mark" transform="translate(${X(1)} 0)"><line y1="${by - hMax - 6}" y2="${by}" stroke="var(--blue-d)" stroke-width="1.6" stroke-dasharray="3.5 3"/><path d="M0 ${by + 1}l5 -7h-10z" fill="var(--blue-d)"/>
          <g class="flag" transform="translate(0 ${by - hMax - 16})"><rect x="-41" y="-11" width="82" height="20" rx="10" fill="var(--blue-l)" stroke="#b9d2fb"/><text class="fv" y="3.5" text-anchor="middle" font-size="12" font-weight="700" fill="var(--blue-d)">expected ${E.toFixed(1)}</text></g></g>
        ${N ? arrow(cx(C), C[1] + C[3] + 6, cx(Dp), Dp[1] - 6) : arrow(C[0] + C[2] + 8, mid(C), Dp[0] - 8, mid(Dp))}
        <text x="${N ? cx(C) + 12 : (C[0] + C[2] + Dp[0]) / 2}" y="${N ? C[1] + C[3] + 20 : mid(C) - 9}" text-anchor="${N ? "start" : "middle"}" font-size="12" fill="#8c939c">÷ 10</text>
        ${panel(...Dp, "var(--blue-l)", "#b9d2fb")}
        ${cap(cx(Dp), Dp[1] + 20, "REWARD", "middle")}
        <text x="${cx(Dp)}" y="${mid(Dp) + (N ? 2 : -2)}" text-anchor="middle" font-family="var(--serif)" font-size="17" fill="var(--blue-d)"><tspan font-style="italic">r</tspan><tspan font-size="11.5" dy="4">prob</tspan></text>
        <text class="num" x="${cx(Dp)}" y="${mid(Dp) + (N ? 32 : 32)}" text-anchor="middle" font-family="var(--serif)" font-size="31" font-weight="600" fill="var(--blue-d)">${(E / 10).toFixed(2)}</text>
      </svg>`;
      svg = d3.select(mount).select("svg"); bars = svg.selectAll(".bars rect"); mark = svg.select(".mark"); flag = svg.select(".fv"); num = svg.select(".num");
      // the flag stays inside the panel
      const clampFlag = (v) => Math.max(C[0] + 46, Math.min(C[0] + C[2] - 46, X(v))) - X(v);
      geo.set = (v) => { mark.attr("transform", `translate(${X(v)} 0)`); svg.select(".flag").attr("transform", `translate(${clampFlag(v)} ${by - hMax - 16})`); flag.text(`expected ${v.toFixed(1)}`); num.text((v / 10).toFixed(2)); };
    }
    function settle(animate) {
      const { by } = geo;
      bars.interrupt(); mark.interrupt(); num.interrupt();
      const grow = (sel) => sel.attr("height", function () { return +this.dataset.h; }).attr("y", function () { return by - this.dataset.h; });
      if (!animate) { grow(bars); geo.set(E); mark.attr("opacity", 1); num.attr("opacity", 1); return; }
      bars.attr("height", 0).attr("y", by);
      grow(bars.transition().delay((_, i) => I.dur(300 + i * 90)).duration(I.dur(520)).ease(d3.easeCubicOut));
      geo.set(1); num.attr("opacity", 0.25);
      mark.attr("opacity", 0).transition().delay(I.dur(1550)).duration(I.dur(250)).attr("opacity", 1)
        .transition().duration(I.dur(1200)).ease(d3.easeCubicInOut).tween("slide", () => (t) => geo.set(1 + (E - 1) * t));
      num.transition().delay(I.dur(1800)).duration(I.dur(600)).attr("opacity", 1);
    }
    return { render() { draw(); settle(false); }, play() { draw(); settle(true); } };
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
    const seq = runner();
    function play() {
      draw();
      const mk = svg.selectAll(".mk"), res = svg.selectAll(".res"), cnt = svg.selectAll(".cnt");
      mk.attr("opacity", 0.16); res.attr("opacity", 0); cnt.select(".num").text("0");
      const steps = [() => I.sleep(350)];
      for (let k = 0; k < T; k++) steps.push(() => {
        mk.filter(function () { return +this.dataset.k === k; }).transition().duration(I.dur(260)).attr("opacity", 1);
        cnt.each(function () {
          const tree = this.dataset.tree === "1", n = tree ? (k < M ? k + 1 : M + G * (k - M + 1)) : G * (k + 1);
          d3.select(this).select(".num").text(n);
        });
        return I.sleep(430);
      });
      steps.push(() => { res.transition().delay((_, i) => I.dur((i % G) * 70)).duration(I.dur(420)).attr("opacity", 1); });
      return seq(steps);
    }
    return { render: draw, play };
  });

  /* ---------------------------------------------------------------- DAVE: scale the token mean down, keep the residual */
  I.register("daveBlock", (el) => {
    const mount = el.querySelector(".diagram");
    const res = [14, -18, 24, -6, 20, -22, 8, -12], MEAN = 74, S = 0.4, bw = 13, gap = 5.5, base = 150;
    const YEL = "#f6c443", BLU = "#6aa5f5";
    let svg;
    function group(x0, mean, cls) {
      return res.map((r, i) => {
        const x = x0 + i * (bw + gap), top = base - mean - Math.max(r, 0), body = mean + Math.min(r, 0);
        return `<g class="${cls}" data-r="${r}" transform="translate(${x} 0)">
          <rect class="m" width="${bw}" y="${base - body}" height="${body}" rx="2.5" fill="${YEL}"/>
          <rect class="r" width="${bw}" y="${r > 0 ? top : base - mean}" height="${Math.abs(r)}" rx="2.5" fill="${r > 0 ? BLU : "none"}" stroke="${BLU}" stroke-width="${r > 0 ? 0 : 1.3}" stroke-dasharray="${r > 0 ? "none" : "2.5 2"}"/></g>`;
      }).join("");
    }
    const span = res.length * (bw + gap) - gap;
    function draw() {
      const W = 420, H = 206, xa = 20, xb = W - 20 - span;
      mount.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="DAVE scales the mean of the image tokens down by a factor s and keeps each token's residual">
        <g font-size="12.5" fill="#33383f"><rect x="${xa}" y="6" width="11" height="11" rx="2.5" fill="${YEL}"/><text x="${xa + 17}" y="16">token mean <tspan font-style="italic">h̄</tspan></text>
          <rect x="${xa + 122}" y="6" width="11" height="11" rx="2.5" fill="${BLU}"/><text x="${xa + 139}" y="16">per-token residual <tspan font-style="italic">h</tspan> − <tspan font-style="italic">h̄</tspan></text></g>
        <line x1="${xa - 8}" x2="${xa + span + 8}" y1="${base}" y2="${base}" stroke="#c8cdd4"/><line x1="${xb - 8}" x2="${xb + span + 8}" y1="${base}" y2="${base}" stroke="#c8cdd4"/>
        ${group(xa, MEAN, "a")}${group(xb, MEAN, "b")}
        <line class="la" x1="${xa - 8}" x2="${xa + span + 8}" y1="${base - MEAN}" y2="${base - MEAN}" stroke="#c99a1b" stroke-width="1.4" stroke-dasharray="4 3"/>
        <line class="lb" x1="${xb - 8}" x2="${xb + span + 8}" y1="${base - MEAN}" y2="${base - MEAN}" stroke="#c99a1b" stroke-width="1.4" stroke-dasharray="4 3"/>
        <path d="M${xa + span + 20} ${base - 46}H${xb - 24}M${xb - 29} ${base - 50.5}l6 4.5-6 4.5" fill="none" stroke="#9aa4b1" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
        <text x="${(xa + span + xb) / 2}" y="${base - 55}" text-anchor="middle" font-size="14" fill="#8a6100"><tspan font-style="italic">h̄</tspan> × <tspan font-style="italic">s</tspan></text>
        <g font-size="13" fill="#5d646e" text-anchor="middle"><text x="${xa + span / 2}" y="${base + 20}">image tokens <tspan font-style="italic">h</tspan></text><text x="${xb + span / 2}" y="${base + 20}">after DAVE, <tspan font-style="italic">h′</tspan></text>
          <text x="${W / 2}" y="${base + 46}" fill="#8c939c" font-size="12.5">one early rollout step, inside one transformer block</text></g></svg>`;
      svg = d3.select(mount).select("svg");
    }
    function settle(animate) {
      const m1 = MEAN * S, dur = animate ? I.dur(1300) : 0, delay = animate ? I.dur(700) : 0;
      svg.selectAll("g.b").each(function () {
        const r = +this.dataset.r, g = d3.select(this), body = m1 + Math.min(r, 0);
        g.select(".m").transition().delay(delay).duration(dur).ease(d3.easeCubicInOut).attr("y", base - body).attr("height", body);
        g.select(".r").transition().delay(delay).duration(dur).ease(d3.easeCubicInOut).attr("y", r > 0 ? base - m1 - r : base - m1);
      });
      svg.select(".lb").transition().delay(delay).duration(dur).ease(d3.easeCubicInOut).attr("y1", base - m1).attr("y2", base - m1);
    }
    return { render() { draw(); settle(false); }, play() { draw(); settle(true); } };
  });
})();
