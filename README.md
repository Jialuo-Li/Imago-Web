# Imago project page

Source of the project page of *Unlocking Compositional Visual Generation via Reinforcement Learning* (Imago),
https://jialuo-li.github.io/Imago-Web/. A push to `main` publishes it through GitHub Pages
(`.github/workflows/pages.yml`).

```bash
python3 -m http.server 8080      # preview at http://localhost:8080
python scripts/build.py          # regenerate data and images after the paper changes
python scripts/check_data.py     # check the generated data against the paper
```

`bash scripts/deploy_pages.sh` copies the page to its earlier address, https://jialuo-li.github.io/imago/.

`index.html` and `static/` are the page; there is no build step for the page itself. `scripts/build.py` reads the
paper's LaTeX repository (`IMAGO_PAPER`, from the environment or a `.env.local` file at the repository root: tables
and figure PDFs) and the figure data in `scripts/sources/`, and writes `static/data/paper-data.js` and `static/img/`.
