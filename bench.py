"""Benchmark : naïf vs plus proche voisin vs optimisé, sur plusieurs jeux aléatoires.

Un gain mesuré sur un seul jeu peut être un cas favorable. On répète donc sur N graines
et plusieurs tailles, puis on rapporte moyenne et écart-type.

Les gains sont calculés PAR COMMANDE SERVIE (coût / commandes servies) pour rester
équitables quand les méthodes ne servent pas le même nombre de commandes.

Usage : python bench.py --seeds 30 --sizes 10 20 40 --time-limit 2
Sorties : bench_results.csv, bench_summary.md (et bench_gain.png si matplotlib est installé)
"""
from __future__ import annotations

import argparse
import statistics as st
import time

import pandas as pd

from core import kpi
from core.baseline import NAIVE_NAME, NN_NAME, naive_plan, nearest_neighbor_plan
from core.loader import build_instance
from core.solver import SOLVER_NAME, solve
from data.generate import default_fleet_df, generate_orders_df


def run(seeds: int, sizes: list[int], time_limit: int) -> pd.DataFrame:
    rows = []
    for n in sizes:
        for seed in range(1, seeds + 1):
            inst, errs, _ = build_instance(generate_orders_df(n, seed), default_fleet_df(n))
            if errs:
                raise RuntimeError(f"Instance invalide (n={n}, seed={seed}) : {errs[:2]}")
            for plan in (naive_plan(inst), nearest_neighbor_plan(inst),
                         solve(inst, time_limit_s=time_limit)):
                s = kpi.summarize(plan, inst)
                rows.append({"n": n, "seed": seed, "method": plan.method,
                             "served": s["served"], "km": s["km"], "cost": s["cost_tnd"],
                             "profit": s["profit_tnd"], "on_time_pct": s["on_time_pct"],
                             "fill_pct": s["avg_fill_pct"], "time_s": s["solve_time_s"],
                             "cost_per_order": s["cost_per_order"],
                             "km_per_order": s["km_per_order"],
                             "penalized_cost": kpi.penalized_cost(plan, inst)})
        print(f"  n={n} terminé ({seeds} jeux)", flush=True)
    return pd.DataFrame(rows)


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    for n, g in df.groupby("n"):
        piv = g.pivot(index="seed", columns="method")
        for ref_name, ref_label in ((NAIVE_NAME, "naïf"), (NN_NAME, "plus proche voisin")):
            cost_gain = [kpi.gain_pct(piv[("cost_per_order", ref_name)][s],
                                      piv[("cost_per_order", SOLVER_NAME)][s]) for s in piv.index]
            km_gain = [kpi.gain_pct(piv[("km_per_order", ref_name)][s],
                                    piv[("km_per_order", SOLVER_NAME)][s]) for s in piv.index]
            pen_ok = (piv[("penalized_cost", SOLVER_NAME)] <= piv[("penalized_cost", ref_name)] + 1e-6)
            out.append({
                "n": n, "référence": ref_label,
                "gain coût/commande (%) moy.": round(st.mean(cost_gain), 1),
                "écart-type": round(st.pstdev(cost_gain), 1),
                "gain km/commande (%) moy.": round(st.mean(km_gain), 1),
                "optimisé ≤ référence (% jeux)": round(100 * pen_ok.mean()),
                "commandes servies (réf.)": round(piv[("served", ref_name)].mean(), 1),
                "commandes servies (opt.)": round(piv[("served", SOLVER_NAME)].mean(), 1),
                "à l'heure réf. (%)": round(piv[("on_time_pct", ref_name)].mean(), 1),
                "à l'heure opt. (%)": round(piv[("on_time_pct", SOLVER_NAME)].mean(), 1),
                "calcul opt. moy. (s)": round(piv[("time_s", SOLVER_NAME)].mean(), 2),
            })
    return pd.DataFrame(out)


def to_markdown(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join(lines)


def plot(summary: pd.DataFrame, path: str) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    fig, ax = plt.subplots(figsize=(7, 4))
    sizes = sorted(summary["n"].unique())
    width = 0.35
    for k, (ref, color) in enumerate((("naïf", "#d62728"), ("plus proche voisin", "#1f77b4"))):
        sub = summary[summary["référence"] == ref].set_index("n").loc[sizes]
        xs = [i + (k - 0.5) * width for i in range(len(sizes))]
        ax.bar(xs, sub["gain coût/commande (%) moy."], width, yerr=sub["écart-type"],
               label=f"vs {ref}", color=color, capsize=3)
    ax.set_xticks(range(len(sizes)))
    ax.set_xticklabels([f"{n} ordres" for n in sizes])
    ax.set_ylabel("Gain de coût par commande servie (%)")
    ax.set_title("Gain de l'optimisation OR-Tools (moyenne ± écart-type)")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    return True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=30)
    ap.add_argument("--sizes", type=int, nargs="+", default=[10, 20, 40])
    ap.add_argument("--time-limit", type=int, default=2)
    ap.add_argument("--out", default=".")
    args = ap.parse_args()
    t0 = time.perf_counter()
    print(f"Benchmark : {args.seeds} jeux x tailles {args.sizes}, limite solveur {args.time_limit}s")
    df = run(args.seeds, args.sizes, args.time_limit)
    summary = summarize(df)
    df.to_csv(f"{args.out}/bench_results.csv", index=False)
    md = to_markdown(summary)
    with open(f"{args.out}/bench_summary.md", "w", encoding="utf-8") as fh:
        fh.write("# Benchmark DeliveryFlow\n\n"
                 f"{args.seeds} jeux aléatoires par taille, limite solveur {args.time_limit} s. "
                 "Données simulées : les gains démontrent la méthode, pas une performance réelle.\n\n"
                 + md + "\n")
    drawn = plot(summary, f"{args.out}/bench_gain.png")
    print(md)
    print(f"\nTerminé en {time.perf_counter() - t0:.0f} s"
          + (" ; graphique : bench_gain.png" if drawn else ""))


if __name__ == "__main__":
    main()
