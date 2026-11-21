"""Agrège eval/results/results.jsonl -> docs/eval_results.md + docs/figures/*.png."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "eval" / "results" / "results.jsonl"
DOCS = ROOT / "docs"
FIG = DOCS / "figures"

# Palette catégorielle validée (validate_palette.js, mode clair : PASS ; contraste WARN -> étiquettes de valeur)
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
INK, MUTED, GRID, SURFACE = "#1f1f1e", "#6b6a64", "#e6e5e0", "#fcfcfb"


def _ms(s: pd.Series, digits: int = 1) -> str:
    s = s.dropna()
    if s.empty:
        return "n/a"
    if len(s) == 1 or s.std() == 0:
        return f"{s.mean():.{digits}f}"
    return f"{s.mean():.{digits}f} ± {s.std():.{digits}f}"


def load() -> pd.DataFrame:
    rows = [json.loads(x) for x in RESULTS.read_text(encoding="utf-8").splitlines() if x.strip()]
    df = pd.DataFrame(rows)
    # garder la dernière exécution de chaque (backend, variant, scenario, rep)
    return df.drop_duplicates(["system", "backend", "variant", "scenario", "rep"], keep="last")


def label(backend: str, system: str) -> str:
    name = {"scripted": "Scripted (playbook)", "ollama": "Ollama llama3.2", "anthropic": "Claude"}.get(backend, backend)
    return f"{name} — {'agents+MCP' if system == 'agent+mcp' else 'baseline 1 prompt'}"


def quality_table(df: pd.DataFrame) -> tuple[str, pd.DataFrame]:
    q = df[(df["variant"].isin(["full", "baseline"])) & (df["scenario"] == "full_cycle")].copy()
    if q.empty:
        return "_Pas de données de qualité._\n", q
    out = ["| Système | n | Bugs injectés détectés (/12) | Faux positifs | Score de mutation (réf.) % | "
           "Exigences couvertes % | Tokens (entrée+sortie) | Coût $ | Appels d'outils |",
           "|---|---|---|---|---|---|---|---|---|"]
    agg = []
    for (b, s), g in q.groupby(["backend", "system"], sort=False):
        tok = g["input_tokens"].fillna(0) + g["output_tokens"].fillna(0)
        out.append(f"| {label(b, s)} | {len(g)} | {_ms(g['bugs_detected'])} | {_ms(g['false_positives'])} | "
                   f"{_ms(g['mutation_ref'])} | {_ms(g['req_coverage'])} | {_ms(tok, 0)} | {_ms(g['cost_usd'], 3)} | "
                   f"{_ms(g['calls'].fillna(0), 0)} |")
        agg.append({"label": label(b, s), "bugs_pct": 100 * g["bugs_detected"].mean() / 12,
                    "mutation": g["mutation_ref"].mean(), "req": g["req_coverage"].mean()})
    return "\n".join(out) + "\n", pd.DataFrame(agg)


def routing_table(df: pd.DataFrame) -> tuple[str, pd.DataFrame]:
    a = df[df["system"] == "agent+mcp"]
    out = ["| Backend | Variante | Runs | Route correcte % | Précision routage | Rappel routage | Réussite % | "
           "Appels/scénario | Tokens/scénario | Coût $/scénario |", "|---|---|---|---|---|---|---|---|---|---|"]
    agg = []
    for (b, v), g in a.groupby(["backend", "variant"], sort=False):
        tok = g["input_tokens"].fillna(0) + g["output_tokens"].fillna(0)
        out.append(f"| {b} | {v} | {len(g)} | {100 * g['route_ok'].mean():.0f} | {_ms(g['precision'], 2)} | "
                   f"{_ms(g['recall'], 2)} | {100 * g['success'].mean():.0f} | {_ms(g['calls'], 1)} | {_ms(tok, 0)} | "
                   f"{_ms(g['cost_usd'], 3)} |")
        agg.append({"label": f"{b} / {v}", "precision": g["precision"].mean(), "recall": g["recall"].mean()})
    return "\n".join(out) + "\n", pd.DataFrame(agg)


def per_scenario(df: pd.DataFrame) -> str:
    a = df[(df["system"] == "agent+mcp") & (df["variant"] == "full")]
    backends = list(dict.fromkeys(a["backend"]))
    head = "| Scénario | " + " | ".join(f"{b} : P / R / réussite" for b in backends) + " |"
    out = [head, "|---|" + "---|" * len(backends)]
    for sc, g in a.groupby("scenario", sort=False):
        cells = []
        for b in backends:
            x = g[g["backend"] == b]
            cells.append("n/a" if x.empty else
                         f"{x['precision'].mean():.2f} / {x['recall'].mean():.2f} / {100 * x['success'].mean():.0f} %")
        out.append(f"| {sc} | " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


def ablation_table(df: pd.DataFrame) -> str:
    a = df[(df["system"] == "agent+mcp")]
    out = []
    for b, gb in a.groupby("backend", sort=False):
        variants = list(dict.fromkeys(gb["variant"]))
        if len(variants) < 2:
            continue
        ab_scen = set(gb[gb["variant"] != "full"]["scenario"])
        gb = gb[gb["scenario"].isin(ab_scen)]
        out += [f"### Backend {b}", "", "| Variante | Précision | Rappel | Réussite % | Bugs (full_cycle) | "
                "Mutation réf. (full_cycle) % | Appels |", "|---|---|---|---|---|---|---|"]
        for v in variants:
            g = gb[gb["variant"] == v]
            fc = g[g["scenario"] == "full_cycle"]
            out.append(f"| {v} | {_ms(g['precision'], 2)} | {_ms(g['recall'], 2)} | {100 * g['success'].mean():.0f} | "
                       f"{_ms(fc['bugs_detected']) if 'bugs_detected' in fc else 'n/a'} | "
                       f"{_ms(fc['mutation_ref']) if 'mutation_ref' in fc else 'n/a'} | {_ms(g['calls'], 1)} |")
        out.append("")
    return "\n".join(out) + "\n" if out else "_Pas d'ablation exécutée._\n"


def _style(ax) -> None:
    ax.set_facecolor(SURFACE)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def grouped_bars(data: pd.DataFrame, metrics: list[tuple[str, str]], title: str, ylabel: str, path: Path,
                 ymax: float = 100) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    n_groups, n_series = len(metrics), len(data)
    fig, ax = plt.subplots(figsize=(max(6.5, 2.2 * n_groups + 1.5), 4.2), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    _style(ax)
    width = 0.8 / n_series
    for i, (_, row) in enumerate(data.iterrows()):
        xs = [g + (i - (n_series - 1) / 2) * width for g in range(n_groups)]
        vals = [row[m] for m, _ in metrics]
        bars = ax.bar(xs, vals, width=width * 0.92, color=SERIES[i % len(SERIES)], label=row["label"],
                      edgecolor=SURFACE, linewidth=1)
        for b, v in zip(bars, vals, strict=True):
            ax.annotate(f"{v:.0f}" if ymax > 2 else f"{v:.2f}", (b.get_x() + b.get_width() / 2, b.get_height()),
                        ha="center", va="bottom", fontsize=8, color=INK, xytext=(0, 2), textcoords="offset points")
    ax.set_xticks(range(n_groups), [lab for _, lab in metrics], color=INK)
    ax.set_ylim(0, ymax * 1.08)
    ax.set_ylabel(ylabel, color=MUTED, fontsize=9)
    ax.set_title(title, loc="left", color=INK, fontsize=11, pad=12)
    ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=min(n_series, 2),
              labelcolor=INK)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def build() -> Path:
    if not RESULTS.exists():
        raise SystemExit("aucun résultat : lancer d'abord python -m eval.run_eval")
    df = load()
    qmd, qagg = quality_table(df)
    rmd, ragg = routing_table(df)
    if not qagg.empty:
        grouped_bars(qagg, [("bugs_pct", "Bugs détectés (% des 12)"), ("mutation", "Score de mutation (réf.)"),
                            ("req", "Exigences couvertes")], "Qualité des suites produites (scénario full_cycle)", "%",
                     FIG / "quality.png")
    if not ragg.empty:
        grouped_bars(_transpose(ragg), [(c, c) for c in ragg["label"]],
            "Routage des outils par variante (moyenne sur les scénarios)", "score (0-1)", FIG / "routing.png", ymax=1)
    n_runs = len(df)
    md = [
        "# Résultats de l'évaluation", "",
        f"_{n_runs} exécutions agrégées depuis `eval/results/results.jsonl` — régénérer : "
        "`uv run python tasks.py eval` (ou `python -m eval.run_eval --report-only`)._", "",
        "Lecture : **Scripted** = politique de testeur expert codée en dur (choix d'outils déterministes, oracle tiré "
        "des exigences) — ce n'est pas un LLM, c'est une référence reproductible. **Ollama llama3.2** = petit LLM "
        "local (3 B) qui choisit réellement ses outils d'après leurs descriptions MCP. **Baseline** = un seul prompt "
        "« écris des tests pytest pour ce code » avec le code et les exigences, sans MCP ni boucle.", "",
        "Les mesures de qualité portent sur la suite produite, rejouée contre la vérité terrain : référence saine "
        "(faux positifs) et 12 variantes contenant chacune un seul bug injecté ; le score de mutation est mesuré sur la "
        "référence saine (40 mutants, graine 0).", "",
        "## 1. Agents + MCP vs baseline (scénario full_cycle)", "", qmd, "",
        "![Qualité](figures/quality.png)", "",
        "## 2. Routage des outils", "",
        "Précision = appels d'outils attendus ou acceptables / appels ; rappel = outils attendus appelés / attendus "
        "(ensembles définis dans `eval/scenarios.yaml`).", "", rmd, "", "![Routage](figures/routing.png)", "",
        "### Détail par scénario (variante complète)", "", per_scenario(df), "",
        "## 3. Ablations", "",
        "(a) `no_pesticide` : sans boucle mutation → tests ciblés ; (b) `no_assess_risk` : outil de risque retiré ; "
        "(c) `minimal_desc` : descriptions MCP réduites à « Outil <nom>. ». Avec le backend scripted, (c) est sans "
        "effet par construction (la politique ignore les descriptions) : seule la ligne LLM est informative.", "",
        ablation_table(df),
    ]
    out = DOCS / "eval_results.md"
    out.write_text("\n".join(md), encoding="utf-8", newline="\n")
    return out


def _transpose(ragg: pd.DataFrame) -> pd.DataFrame:
    """Séries = précision / rappel ; groupes = backend/variante."""
    rows = []
    for metric, lab in (("precision", "Précision"), ("recall", "Rappel")):
        r = {"label": lab}
        for _, x in ragg.iterrows():
            r[x["label"]] = x[metric]
        rows.append(r)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    print(build())
