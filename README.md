# Imago project page

Source of the project page of *Unlocking Compositional Visual Generation via Reinforcement Learning* (Imago),
live at https://jialuo-li.github.io/imago/.

```bash
python3 -m http.server 8080                          # preview at http://localhost:8080
python scripts/build.py                              # regenerate data and images after the paper changes
python scripts/check_data.py                         # check the generated data against the paper
bash scripts/deploy_pages.sh "Sync with the paper"   # publish
```

`index.html` and `static/` are the page; there is no build step for the page itself. `scripts/build.py` reads the
paper's LaTeX repository (`IMAGO_PAPER`: tables and figure PDFs) and the figure data in `scripts/sources/`, and
writes `static/data/paper-data.js` and `static/img/`. `IMAGO_PAPER`, and optionally `IMAGO_SSH_KEY`,
`IMAGO_GIT_NAME` and `IMAGO_GIT_EMAIL` for deploying, come from the environment or from a `.env.local` file at the
repository root.
