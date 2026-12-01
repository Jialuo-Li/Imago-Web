# Imago project page

Source of the project page of *Unlocking Compositional Visual Generation via Reinforcement Learning* (Imago),
live at https://jialuo-li.github.io/imago/.

```bash
python3 -m http.server 8080                          # preview at http://localhost:8080
python scripts/build.py                              # regenerate data and images after the paper changes
bash scripts/deploy_pages.sh "Sync with the paper"   # publish
```

`index.html` and `static/` are the page; there is no build step for the page itself. The two scripts read
`IMAGO_PAPER` and `IMAGO_FIGSRC` (the paper's LaTeX repository and its figure scripts), and optionally
`IMAGO_SSH_KEY`, `IMAGO_GIT_NAME` and `IMAGO_GIT_EMAIL`, from the environment or from a `.env.local` file at the
repository root.
