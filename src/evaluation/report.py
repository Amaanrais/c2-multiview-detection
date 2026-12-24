"""Judge the saved training runs by the fixed rules: D-12 verdicts, D-06 check and the D-16 bootstrap.

    python -m src.evaluation.report       # prints the verdicts, writes two tables to reports/results/
"""
from src import config as C
from src.evaluation import bootstrap, judge
from src.evaluation.runs import collect


def main() -> None:
    runs = collect()
    print(len(runs), "runs")
    for r in judge.confirmatory(runs):
        print(f"{r['comparison']:16s} {r['mean_diff']:+.4f}  positive folds {r['rounds_positive']}/{r['n_rounds']}  {r['verdict']}")
    print("D-06:", judge.d06(runs)["outcome"])
    groups = bootstrap.group_recall(runs, ["V1", "V1+V2", "V1+V3", "V1+V2+V3"])
    groups.write_csv(C.RESULTS / "c2_group_recall.csv")
    boot = bootstrap.bootstrap_table(groups)
    boot.write_csv(C.RESULTS / "bootstrap_c2_groups.csv")
    print(boot)


if __name__ == "__main__":
    main()
