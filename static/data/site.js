/* Page settings that are not paper data: authors, links and the BibTeX entry.
   Every link is a button; while its url is empty the button shows "coming soon". Fill in the url when it is public.
   icon: paper, arxiv, github, hf or quote (static/js/icons.js). */
window.SITE = {
  authors: [
    { name: "Jialuo Li", url: "https://jialuo-li.github.io/" },
    { name: "Chieh-Yun Chen", url: "https://scholar.google.com/citations?user=GyMuDGAAAAAJ" },
    { name: "Jiannan Huang", url: "https://rbrq03.github.io/" },
    { name: "Min Shi", url: "https://openreview.net/profile?id=~Min_Shi2" },
    { name: "Fengzhe Zhou", url: "https://github.com/Leymore" },
    { name: "Humphrey Shi", url: "https://www.humphreyshi.com/" },
  ],
  affiliation: "Georgia Tech",
  links: [
    { label: "Paper", icon: "paper", url: "https://arxiv.org/pdf/2612.16496", primary: true },
    { label: "arXiv", icon: "arxiv", url: "https://arxiv.org/abs/2612.16496" },
    { label: "Code", icon: "github", url: "https://github.com/SHI-Labs/Imago" },
    { label: "Eval", icon: "github", url: "https://github.com/SHI-Labs/ImgEval" },
    { label: "Models & Data", icon: "hf", url: "https://huggingface.co/collections/shi-labs/imago" },
    { label: "BibTeX", icon: "quote", url: "#citation" },
  ],
  bibtex: `@misc{li2026unlockingcompositionalvisualgeneration,
      title={Unlocking Compositional Visual Generation via Reinforcement Learning},
      author={Jialuo Li and Chieh-Yun Chen and Jiannan Huang and Min Shi and Fengzhe Zhou and Humphrey Shi},
      year={2026},
      eprint={2612.16496},
      archivePrefix={arXiv},
      primaryClass={cs.CV},
      url={https://arxiv.org/abs/2612.16496},
}`,
};
