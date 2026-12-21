# Run the benchmarks locally

On the `comparison` branch, put your builds of `silq`, `hqir` and `qasmviz` on `PATH`.
From the repository root, use a Python 3.12 environment for these commands.

```sh
cd comparison
python -m pip install -r requirements.txt
python run_comparison.py --no-publish
```

After rebuilding a compiler, rerun just the last command from this folder.
[run_comparison.py](run_comparison.py) runs all 31 benchmarks and updates
[paper_tables.tex](paper_tables.tex) locally without publishing the PDF.
