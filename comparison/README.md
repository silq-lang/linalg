# Run the benchmarks locally

Put `silq`, `hqir`, `qasmviz` and `pdflatex` on your `PATH`.
Your LaTeX installation needs the `geometry`, `array` and `booktabs` packages.
From the repository root on the `comparison` branch, use a Python 3.12 environment for these commands.

```sh
cd comparison
python -m pip install -r requirements.txt
python run_comparison.py --no-publish
```

[run_comparison.py](run_comparison.py) runs all 31 benchmarks, updates
[paper_tables.tex](paper_tables.tex) and uses `pdflatex` to build `paper_tables.pdf`
automatically. `--no-publish` keeps the PDF local.

After rebuilding a compiler, rerun only the last command from this folder.
