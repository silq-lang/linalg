# Run the benchmarks locally

Install [Tectonic](https://tectonic-typesetting.github.io/) and put `tectonic`, `silq`, `hqir` and `qasmviz` on `PATH`.
From the repository root on the `comparison` branch, use a Python 3.12 environment for these commands.

```sh
cd comparison
python -m pip install -r requirements.txt
python run_comparison.py --no-publish
```

After rebuilding a compiler, rerun just the last command from this folder.
[run_comparison.py](run_comparison.py) runs all 31 benchmarks and updates
[paper_tables.tex](paper_tables.tex) and automatically compiles `paper_tables.pdf` in this folder.
`--no-publish` keeps the PDF local.
