"""
Doit build file for the Treasury cash-futures basis pipeline.

Pipeline stages:
1. pull_bbg: Bloomberg futures + OIS data (requires a Bloomberg Terminal;
   skipped when unavailable, in which case cached files in _data are used)
2. pull_wrds_crsp_treasury: CRSP daily prices of all Treasury notes and bonds (requires WRDS)
   pull_wrds_futures: volume of each futures contract (requires WRDS)
3. format_bbg: combine per-tenor futures files; build last-day mapping
4. calc_bbg: basis using Bloomberg's implied repo (the paper's method)
   calc_adj: basis with the best issued bond and delivery date for the short
   (building on Lord and Zhalilo)
   calc_crsp: the same without Bloomberg's bond fields, to compare
5. calc_versions: treasury_sf_basis, with the main series and the versions above
6. format: the main series in the FTSFR long format
7. compare_to_papers: our numbers next to Table 1 of Siriwardane et al.
8. test: checks of the inputs, the code, and the datasets
9. run_notebooks, generate_charts, generate_pipeline_site
"""

import os
import platform
import sys
from pathlib import Path

import chartbook
from doit.exceptions import TaskFailed
from doit.tools import run_once

sys.path.insert(1, "./src/")


# Bloomberg Terminal check - runs at module load time
def _check_bloomberg_terminal():
    """
    Pull from Bloomberg only when asked to: BLOOMBERG_TERMINAL_OPEN=1.

    Without it, `doit` uses the Bloomberg data in _data and asks nothing. SKIP_BLOOMBERG=1
    turns the pull off even when BLOOMBERG_TERMINAL_OPEN is set.
    """

    def is_set(name):
        return os.environ.get(name, "").lower() in ("true", "1", "yes")

    return is_set("BLOOMBERG_TERMINAL_OPEN") and not is_set("SKIP_BLOOMBERG")


BLOOMBERG_AVAILABLE = _check_bloomberg_terminal()

BASE_DIR = chartbook.env.get_project_root()
DATA_DIR = BASE_DIR / "_data"
OUTPUT_DIR = BASE_DIR / "_output"
DATAFRAME_DOCS = sorted(Path("docs_src/dataframes").glob("*.md"))
OS_TYPE = "nix" if platform.system() != "Windows" else "windows"

# A download that fails stops only the tasks that need it.
DOIT_CONFIG = {"continue": True}

TENORS = [2, 5, 10, 20, 30]
FUTURES_FILES = [
    DATA_DIR / f"treasury_{tenor}y_{leg}.parquet" for tenor in TENORS for leg in (1, 2)
]
WRDS_FUTURES_FILE = DATA_DIR / "wrds_treasury_futures.parquet"


## Helpers for handling Jupyter Notebook tasks
os.environ["PYDEVD_DISABLE_FILE_VALIDATION"] = "1"


# fmt: off
def jupyter_execute_notebook(notebook_path):
    return f"jupyter nbconvert --execute --to notebook --ClearMetadataPreprocessor.enabled=True --inplace {notebook_path}"
def jupyter_to_html(notebook_path, output_dir=OUTPUT_DIR):
    return f"jupyter nbconvert --to html --output-dir={output_dir} {notebook_path}"
# fmt: on


def mv(from_path, to_path):
    from_path = Path(from_path)
    to_path = Path(to_path)
    to_path.mkdir(parents=True, exist_ok=True)
    if OS_TYPE == "nix":
        command = f"mv {from_path} {to_path}"
    else:
        command = f"move {from_path} {to_path}"
    return command


def _use_bloomberg_data_on_disk(*files):
    """The pull task of a run without a pull: nothing to do, or a clear stop if a file is missing."""
    missing = [Path(file).name for file in files if not Path(file).exists()]
    message = (
        f"Not in _data: {', '.join(missing)}. This data comes from Bloomberg. Copy the files into "
        "_data, or open the Bloomberg Terminal and pull them: "
        "BLOOMBERG_TERMINAL_OPEN=1 uv run --extra bloomberg doit"
    )
    return {
        "actions": [lambda: TaskFailed(message)] if missing else [],
        "verbosity": 2,
        "task_dep": ["config"],
    }


def task_config():
    """Create directories for data and output."""

    def create_dirs():
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    return {
        "actions": [create_dirs],
        "targets": [DATA_DIR, OUTPUT_DIR],
        # doit cannot fingerprint a folder, so without this the task would run every time.
        "uptodate": [run_once],
        "verbosity": 2,
    }


def task_pull_bbg():
    """Pull Treasury futures and OIS data from Bloomberg (Bloomberg Terminal)."""
    if not BLOOMBERG_AVAILABLE:
        return _use_bloomberg_data_on_disk(DATA_DIR / "ois.parquet", *FUTURES_FILES)
    return {
        "actions": ["python src/pull_bbg_basis_treas_sf.py"],
        "file_dep": ["src/pull_bbg_basis_treas_sf.py"],
        "targets": [DATA_DIR / "ois.parquet", *FUTURES_FILES],
        "verbosity": 2,
        "task_dep": ["config"],
    }


def task_pull_wrds_crsp_treasury():
    """Pull CRSP daily prices of all Treasury notes and bonds from WRDS (WRDS login)."""
    return {
        "actions": ["python src/pull_crsp_treasury.py"],
        "file_dep": ["src/pull_crsp_treasury.py"],
        "targets": [DATA_DIR / "crsp_treasury_notes_bonds.parquet"],
        "verbosity": 2,
        "task_dep": ["config"],
    }


def task_pull_wrds_futures():
    """Pull volume, open interest and settlement prices of the Treasury futures from WRDS (WRDS login)."""
    return {
        "actions": ["python src/pull_wrds_treasury_futures.py"],
        "file_dep": ["src/pull_wrds_treasury_futures.py"],
        "targets": [WRDS_FUTURES_FILE],
        "verbosity": 2,
        # After the other pull: if its login fails, there is no second login attempt.
        "task_dep": ["config", "pull_wrds_crsp_treasury"],
    }


def task_format_bbg():
    """Combine per-tenor futures files and build the last-day mapping."""
    return {
        "actions": ["python src/format_bbg_basis_treas_sf.py"],
        "file_dep": [
            "src/format_bbg_basis_treas_sf.py",
            "src/pull_wrds_treasury_futures.py",
            WRDS_FUTURES_FILE,
            *FUTURES_FILES,
        ],
        "targets": [
            DATA_DIR / "treasury_df.parquet",
            DATA_DIR / "last_day.parquet",
        ],
        "verbosity": 2,
        "task_dep": ["pull_bbg", "pull_wrds_futures"],
    }


def task_calc_bbg():
    """Calculate the basis using Bloomberg's implied repo (the paper's method)."""
    return {
        "actions": ["python src/calc_basis_bloomberg.py"],
        "file_dep": [
            "src/calc_basis_bloomberg.py",
            "src/format_bbg_basis_treas_sf.py",
            "src/pull_wrds_treasury_futures.py",
            DATA_DIR / "treasury_df.parquet",
            DATA_DIR / "last_day.parquet",
            DATA_DIR / "ois.parquet",
        ],
        "targets": [DATA_DIR / "basis_treas_sf_bbg.parquet"],
        "verbosity": 2,
        "task_dep": ["format_bbg"],
    }


def task_calc_adj():
    """Calculate the basis with the best issued bond and delivery date.

    The intermediate implied-repo file keeps the days with bad data and the
    untraded days; only the basis file is cleaned.
    """
    return {
        "actions": ["python src/calc_basis_delivery_adjusted.py"],
        "file_dep": [
            "src/calc_basis_bloomberg.py",
            "src/calc_basis_delivery_adjusted.py",
            "src/deliverable_bonds.py",
            "src/format_bbg_basis_treas_sf.py",
            "src/pull_crsp_treasury.py",
            "src/pull_wrds_treasury_futures.py",
            DATA_DIR / "crsp_treasury_notes_bonds.parquet",
            WRDS_FUTURES_FILE,
            DATA_DIR / "ois.parquet",
            *FUTURES_FILES,
        ],
        "targets": [
            DATA_DIR / "basis_treas_sf_adj.parquet",
            DATA_DIR / "basis_days_left_out.parquet",
            DATA_DIR / "bond_and_delivery_day.parquet",
            DATA_DIR / "implied_repo_delivery_adjusted.parquet",
            DATA_DIR / "holding_period_days.parquet",
            DATA_DIR / "ois_at_holding_period.parquet",
        ],
        "verbosity": 2,
        "task_dep": ["pull_bbg", "pull_wrds_crsp_treasury", "pull_wrds_futures"],
    }


def task_calc_crsp():
    """Calculate the basis with CRSP bond prices only, to compare."""
    return {
        "actions": ["python src/calc_basis_crsp_prices.py"],
        "file_dep": [
            "src/calc_basis_crsp_prices.py",
            "src/calc_basis_bloomberg.py",
            "src/calc_basis_delivery_adjusted.py",
            "src/deliverable_bonds.py",
            "src/format_bbg_basis_treas_sf.py",
            "src/pull_crsp_treasury.py",
            "src/pull_wrds_treasury_futures.py",
            DATA_DIR / "crsp_treasury_notes_bonds.parquet",
            WRDS_FUTURES_FILE,
            DATA_DIR / "ois.parquet",
            *FUTURES_FILES,
        ],
        "targets": [DATA_DIR / "basis_treas_sf_crsp.parquet"],
        "verbosity": 2,
        "task_dep": ["pull_bbg", "pull_wrds_crsp_treasury", "pull_wrds_futures"],
    }


def task_calc_versions():
    """The main series and the other ways to calculate the basis, side by side."""
    return {
        "actions": ["python src/calc_basis_versions.py"],
        "file_dep": [
            "src/calc_basis_versions.py",
            "src/calc_basis_bloomberg.py",
            "src/calc_basis_crsp_prices.py",
            "src/calc_basis_delivery_adjusted.py",
            "src/deliverable_bonds.py",
            "src/format_bbg_basis_treas_sf.py",
            "src/pull_crsp_treasury.py",
            "src/pull_wrds_treasury_futures.py",
            DATA_DIR / "crsp_treasury_notes_bonds.parquet",
            WRDS_FUTURES_FILE,
            DATA_DIR / "ois.parquet",
            *FUTURES_FILES,
            DATA_DIR / "basis_treas_sf_adj.parquet",
            DATA_DIR / "basis_treas_sf_bbg.parquet",
            DATA_DIR / "basis_treas_sf_crsp.parquet",
            DATA_DIR / "basis_days_left_out.parquet",
        ],
        "targets": [DATA_DIR / "treasury_sf_basis.parquet"],
        "verbosity": 2,
        "task_dep": ["calc_bbg", "calc_adj", "calc_crsp"],
    }


def task_format():
    """Create the FTSFR standardized dataset (the main series)."""
    return {
        "actions": ["python src/create_ftsfr_datasets.py"],
        "file_dep": [
            "src/create_ftsfr_datasets.py",
            "src/calc_basis_versions.py",
            DATA_DIR / "treasury_sf_basis.parquet",
        ],
        "targets": [DATA_DIR / "ftsfr_treasury_sf_basis.parquet"],
        "verbosity": 2,
        "task_dep": ["calc_versions"],
    }


def task_compare_to_papers():
    """Write our numbers next to Table 1 of Siriwardane, Sunderam, and Wallen."""
    return {
        "actions": ["python src/compare_to_papers.py"],
        "file_dep": [
            "src/compare_to_papers.py",
            DATA_DIR / "treasury_sf_basis.parquet",
        ],
        "targets": [OUTPUT_DIR / "table_1.csv"],
        "verbosity": 2,
        "task_dep": ["calc_versions"],
    }


def task_test():
    """Check the input data, the code and the finished datasets."""
    return {
        "actions": ["python -m pytest -q"],
        "file_dep": [
            *sorted(Path("src").glob("*.py")),
            *sorted(Path("tests").glob("*.py")),
            "chartbook.toml",
            "dodo.py",
            *DATAFRAME_DOCS,
            *FUTURES_FILES,
            DATA_DIR / "ois.parquet",
            DATA_DIR / "crsp_treasury_notes_bonds.parquet",
            WRDS_FUTURES_FILE,
            DATA_DIR / "basis_days_left_out.parquet",
            DATA_DIR / "bond_and_delivery_day.parquet",
            DATA_DIR / "treasury_sf_basis.parquet",
            DATA_DIR / "ftsfr_treasury_sf_basis.parquet",
        ],
        "verbosity": 2,
        "task_dep": ["compare_to_papers", "format"],
    }


notebook_tasks = {
    "summary_treasury_sf_basis_ipynb": {
        "path": "./src/summary_treasury_sf_basis_ipynb.py",
        "file_dep": [
            DATA_DIR / "treasury_sf_basis.parquet",
        ],
        "targets": [],
    },
}
notebook_files = []
for notebook in notebook_tasks.keys():
    pyfile_path = Path(notebook_tasks[notebook]["path"])
    notebook_files.append(pyfile_path)


def task_run_notebooks():
    """Execute summary notebook and convert to HTML."""
    for notebook in notebook_tasks.keys():
        pyfile_path = Path(notebook_tasks[notebook]["path"])
        notebook_path = pyfile_path.with_suffix(".ipynb")
        yield {
            "name": notebook,
            "actions": [
                f"jupytext --to notebook --output {notebook_path} {pyfile_path}",
                jupyter_execute_notebook(notebook_path),
                jupyter_to_html(notebook_path),
                mv(notebook_path, OUTPUT_DIR),
            ],
            "file_dep": [
                pyfile_path,
                *notebook_tasks[notebook]["file_dep"],
            ],
            "targets": [
                OUTPUT_DIR / f"{notebook}.html",
                *notebook_tasks[notebook]["targets"],
            ],
            "clean": True,
            "task_dep": ["calc_versions"],
        }


def task_generate_charts():
    """Generate charts for the Treasury cash-futures basis."""
    return {
        "actions": ["python src/plot_figures.py"],
        "file_dep": [
            "src/plot_figures.py",
            DATA_DIR / "treasury_sf_basis.parquet",
        ],
        "targets": [
            OUTPUT_DIR / "treasury_sf_basis.html",
            OUTPUT_DIR / "treasury_sf_basis_bbg.html",
            OUTPUT_DIR / "treasury_sf_basis_comparison.html",
        ],
        "verbosity": 2,
        "task_dep": ["calc_versions"],
    }


def task_generate_pipeline_site():
    """Generate chartbook documentation site."""
    return {
        "actions": ["chartbook docs build -f"],
        "file_dep": [
            "chartbook.toml",
            "docs_src/replication_notes.md",
            *DATAFRAME_DOCS,
            "README.md",
            *notebook_files,
            OUTPUT_DIR / "treasury_sf_basis.html",
            OUTPUT_DIR / "treasury_sf_basis_bbg.html",
            OUTPUT_DIR / "treasury_sf_basis_comparison.html",
        ],
        "targets": [BASE_DIR / "docs" / "index.html"],
        "verbosity": 2,
        "task_dep": ["run_notebooks", "generate_charts"],
    }
