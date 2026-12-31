"""Judge the saved training runs by the fixed rules: D-12 verdicts, D-06 check and the D-16 bootstrap.

    python -m src.evaluation.report       # prints the verdicts, writes two tables to reports/results/

In a fresh clone (no data/ or models/) the verdicts come from the committed runs, and the bootstrap from the committed
recall per C2 server.
"""
import polars as pl

from src import config as C
from src.evaluation import bootstrap, judge
from src.evaluation.runs import collect


def main() -> None:
    runs = collect()
    print(len(runs), "runs")
    for r in judge.confirmatory(runs):
        print(f"{r['comparison']:16s} {r['mean_diff']:+.4f}  positive folds {r['rounds_positive']}/{r['n_rounds']}  {r['verdict']}")
    print("D-06:", judge.d06(runs)["outcome"])
    table = C.RESULTS / "c2_group_recall.csv"
    if C.FEATURES.exists() and C.PREDICTIONS.exists():
        groups = bootstrap.group_recall(runs, ["V1", "V1+V2", "V1+V3", "V1+V2+V3"])
        groups.write_csv(table)
    else:
        print("No local features and predictions: using the committed", table.relative_to(C.ROOT))
        groups = pl.read_csv(table)
    boot = bootstrap.bootstrap_table(groups)
    boot.write_csv(C.RESULTS / "bootstrap_c2_groups.csv")
    print(boot)


if __name__ == "__main__":
    main()
