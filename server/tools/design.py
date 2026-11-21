"""Activité « Conception des tests » : techniques boîte noire déterministes.

Valeurs limites, partitions d'équivalence, table de décision, pairwise, tests de propriétés (hypothesis).
"""

from __future__ import annotations

import ast
import datetime as dt
import itertools
from typing import Any

from mcp.server.fastmcp import FastMCP

builtins_max = max  # les outils masquent `min`/`max` (noms de paramètres exposés au LLM)

# ============================================================ valeurs limites


def _num(x: float, kind: str) -> int | float:
    return int(x) if kind == "int" else round(x, 10)


def generate_boundary_values(kind: str, min: Any, max: Any, step: float | None = None,
                             name: str = "x") -> dict:
    """Analyse des valeurs limites à 3 valeurs : min-ε, min, min+ε, max-ε, max, max+ε."""
    kind = kind.lower()
    values: list[tuple[Any, bool, str]] = []
    if kind in ("int", "float"):
        eps = step if step is not None else (1 if kind == "int" else 0.01)
        lo, hi = float(min), float(max)
        if lo > hi:
            raise ValueError("min > max")
        raw = [(lo - eps, False, "min-1"), (lo, True, "min"), (lo + eps, True, "min+1"),
               (hi - eps, True, "max-1"), (hi, True, "max"), (hi + eps, False, "max+1")]
        values = [(_num(v, kind), ok, lab) for v, ok, lab in raw]
    elif kind == "string":
        lo, hi = int(min), int(max)
        for n, ok, lab in [(lo - 1, False, "len min-1"), (lo, True, "len min"), (lo + 1, True, "len min+1"),
                           (hi - 1, True, "len max-1"), (hi, True, "len max"), (hi + 1, False, "len max+1")]:
            if n >= 0:
                values.append(("a" * n, ok, lab))
    elif kind == "date":
        lo_d, hi_d = dt.date.fromisoformat(str(min)), dt.date.fromisoformat(str(max))
        d = dt.timedelta(days=int(step or 1))
        values = [((lo_d - d).isoformat(), False, "min-1"), (lo_d.isoformat(), True, "min"),
                  ((lo_d + d).isoformat(), True, "min+1"), ((hi_d - d).isoformat(), True, "max-1"),
                  (hi_d.isoformat(), True, "max"), ((hi_d + d).isoformat(), False, "max+1")]
    else:
        raise ValueError(f"type non supporté : {kind} (int, float, string, date)")
    seen: set = set()
    out = []
    for v, ok, lab in values:  # dédoublonnage si min+1 == max-1 etc.
        if v in seen:
            continue
        seen.add(v)
        out.append({"value": v, "valid": ok, "label": lab})
    return {"parameter": name, "kind": kind, "values": out, "list": [o["value"] for o in out]}


# ======================================================= classes d'équivalence


def generate_equivalence_classes(name: str, type: str, min: float | None = None, max: float | None = None,
                                 values: list | None = None, partitions: list[dict] | None = None) -> dict:
    """Partitions valides / invalides et un représentant par classe."""
    t = type.lower()
    classes: list[dict] = []

    def add(cid: str, desc: str, valid: bool, rep: Any) -> None:
        classes.append({"id": f"EC-{len(classes) + 1}", "name": cid, "description": desc, "valid": valid,
                        "representative": rep})

    if t in ("int", "float"):
        if min is None or max is None:
            raise ValueError("min et max requis pour un domaine numérique")
        cast = int if t == "int" else float
        if partitions:
            for p in partitions:
                lo, hi = p["min"], p["max"]
                add(p.get("name", f"[{lo},{hi}]"), f"{lo} <= {name} <= {hi}", True, cast((lo + hi) / 2))
        else:
            add("valide", f"{min} <= {name} <= {max}", True, cast((min + max) / 2))
        gap = cast(builtins_max(1, (max - min) / 2))
        add("trop_petit", f"{name} < {min}", False, cast(min - gap))
        add("trop_grand", f"{name} > {max}", False, cast(max + gap))
        add("type_invalide", f"{name} non numérique", False, "abc")
        add("absent", f"{name} manquant (None)", False, None)
    elif t == "enum":
        if not values:
            raise ValueError("values requis pour un domaine enum")
        for v in values:
            add(f"valeur_{v}", f"{name} == {v!r}", True, v)
        add("hors_enum", f"{name} hors de {values}", False, "__invalide__")
        add("absent", f"{name} manquant (None)", False, None)
    elif t == "string":
        lo = int(min or 0)
        hi = int(max if max is not None else 255)
        add("longueur_valide", f"{lo} <= len({name}) <= {hi}", True, "a" * ((lo + hi) // 2))
        if lo > 0:
            add("trop_court", f"len({name}) < {lo}", False, "a" * (lo - 1))
        add("trop_long", f"len({name}) > {hi}", False, "a" * (hi + 1))
        add("absent", f"{name} manquant (None)", False, None)
    elif t == "bool":
        add("vrai", f"{name} is True", True, True)
        add("faux", f"{name} is False", True, False)
        add("absent", f"{name} manquant (None)", False, None)
    else:
        raise ValueError(f"type non supporté : {type} (int, float, enum, string, bool)")
    return {"parameter": name, "classes": classes,
            "valid": sum(c["valid"] for c in classes), "invalid": sum(not c["valid"] for c in classes)}


# ============================================================ table de décision


def _matches(combo: dict, when: dict) -> bool:
    return all(combo.get(k) == v for k, v in when.items())


def generate_decision_table(conditions: list[dict], rules: list[dict], default_action: str = "none") -> dict:
    """Table complète (produit cartésien des conditions) puis réduction des colonnes « indifférentes »."""
    names = [c["name"] for c in conditions]
    domains = [c.get("values", [True, False]) for c in conditions]
    full = []
    conflicts = []
    for combo_vals in itertools.product(*domains):
        combo = dict(zip(names, combo_vals, strict=True))
        actions = [r["then"] for r in rules if _matches(combo, r.get("when", {}))]
        if len(set(map(str, actions))) > 1:
            conflicts.append({"conditions": combo, "actions": actions})
        full.append({"conditions": combo, "action": actions[0] if actions else default_action})

    # Réduction : fusionner deux règles qui ne diffèrent que sur une condition dont TOUTES les valeurs
    # mènent à la même action -> la condition devient « - » (indifférente).
    reduced = [dict(r["conditions"]) | {"__action__": r["action"]} for r in full]
    changed = True
    while changed:
        changed = False
        for i, name in enumerate(names):
            groups: dict[tuple, list[dict]] = {}
            for r in reduced:
                key = tuple((n, r[n]) for n in names if n != name) + (("__action__", str(r["__action__"])),)
                groups.setdefault(key, []).append(r)
            new: list[dict] = []
            for _key, rs in groups.items():
                vals = {r[name] for r in rs}
                if len(rs) > 1 and "-" not in vals and len(vals) == len(domains[i]):
                    merged = dict(rs[0])
                    merged[name] = "-"
                    new.append(merged)
                    changed = True
                else:
                    new.extend(rs)
            reduced = new
    reduced_rules = [{"conditions": {n: r[n] for n in names}, "action": r["__action__"]} for r in reduced]
    # Cas minimaux : un cas concret par règle réduite (« - » remplacé par la 1re valeur du domaine)
    minimal = []
    for k, r in enumerate(reduced_rules, 1):
        concrete = {n: (domains[i][0] if r["conditions"][n] == "-" else r["conditions"][n])
                    for i, n in enumerate(names)}
        minimal.append({"id": f"DT-{k}", "inputs": concrete, "expected_action": r["action"]})
    return {"conditions": names, "full_table": full, "full_size": len(full), "reduced_rules": reduced_rules,
            "minimal_cases": minimal, "conflicts": conflicts, "uncovered_by_rules":
            sum(1 for r in full if r["action"] == default_action)}


# ===================================================================== pairwise


def generate_pairwise(parameters: dict[str, list]) -> dict:
    """Glouton déterministe : chaque ligne couvre le maximum de paires (valeur_i, valeur_j) non couvertes."""
    names = list(parameters)
    if len(names) < 2:
        raise ValueError("au moins 2 paramètres")
    doms = [list(parameters[n]) for n in names]
    uncovered = {(i, a, j, b) for i, j in itertools.combinations(range(len(names)), 2)
                 for a in range(len(doms[i])) for b in range(len(doms[j]))}
    total_pairs = len(uncovered)
    rows: list[list[int]] = []
    while uncovered:
        i, a, j, b = min(uncovered)
        row: list[int | None] = [None] * len(names)
        row[i], row[j] = a, b
        for k in range(len(names)):
            if row[k] is not None:
                continue
            best, best_gain = 0, -1
            for v in range(len(doms[k])):
                gain = sum(1 for m, w in enumerate(row) if w is not None and
                           ((min(m, k), w if m < k else v, max(m, k), v if m < k else w) in uncovered))
                if gain > best_gain:
                    best, best_gain = v, gain
            row[k] = best
        full_row = [int(x) for x in row]  # type: ignore[arg-type]
        for m, n in itertools.combinations(range(len(names)), 2):
            uncovered.discard((m, full_row[m], n, full_row[n]))
        rows.append(full_row)
    cases = [{n: doms[k][v] for k, (n, v) in enumerate(zip(names, r, strict=True))} for r in rows]
    cartesian = 1
    for d in doms:
        cartesian *= len(d)
    return {"parameters": names, "cases": cases, "n_cases": len(cases), "cartesian_size": cartesian,
            "pairs_total": total_pairs, "pairs_covered": total_pairs, "pair_coverage": 1.0}


def pair_coverage(parameters: dict[str, list], cases: list[dict]) -> float:
    """Vérification indépendante de la couverture des paires (utilisée par les tests)."""
    names = list(parameters)
    need = {(n1, v1, n2, v2) for n1, n2 in itertools.combinations(names, 2)
            for v1 in parameters[n1] for v2 in parameters[n2]}
    got = {(n1, c[n1], n2, c[n2]) for c in cases for n1, n2 in itertools.combinations(names, 2)}
    return len(need & got) / len(need)


# =========================================================== tests de propriétés

_ALLOWED_CALLS = {"abs", "round", "min", "max", "len", "isinstance", "float", "int", "all", "any", "sum"}


def _check_expr(expr: str, names: set[str]) -> None:
    tree = ast.parse(expr, mode="eval")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in _ALLOWED_CALLS):
            raise ValueError(f"appel interdit dans l'invariant : {expr}")
        if isinstance(node, ast.Attribute):
            raise ValueError(f"attribut interdit dans l'invariant : {expr}")
        if isinstance(node, ast.Name) and node.id not in names | _ALLOWED_CALLS | {"True", "False", "None"}:
            raise ValueError(f"nom inconnu {node.id!r} dans l'invariant : {expr}")


def _strategy(spec: dict) -> str:
    t = spec.get("type", "float")
    if t == "int":
        return f"st.integers(min_value={int(spec['min'])}, max_value={int(spec['max'])})"
    if t == "float":
        return (f"st.floats(min_value={float(spec['min'])}, max_value={float(spec['max'])}, "
                "allow_nan=False, allow_infinity=False)")
    if t == "enum":
        return f"st.sampled_from({list(spec['values'])!r})"
    if t == "bool":
        return "st.booleans()"
    raise ValueError(f"stratégie inconnue : {t}")


def generate_property_tests(target: str, arguments: dict[str, dict], invariants: list[str],
                            req_ids: list[str] | None = None, max_examples: int = 200,
                            test_name: str | None = None) -> dict:
    """Génère un module pytest + hypothesis vérifiant des invariants sur ``target``."""
    if "." not in target:
        raise ValueError("target doit être qualifié, ex. payroll_service.payslip.payslip")
    module, func = target.rsplit(".", 1)
    names = set(arguments) | {"result"}
    for inv in invariants:
        _check_expr(inv, names)
    fname = test_name or f"test_property_{func}"
    marks = "".join(f'@pytest.mark.req("{r}")\n' for r in (req_ids or []))
    strategies = ", ".join(f"{a}={_strategy(s)}" for a, s in arguments.items())
    params = ", ".join(arguments)
    asserts = "\n".join(f"    assert {inv}, {('invariant violé : ' + inv)!r}" for inv in invariants)
    code = (
        f'"""Tests de propriétés générés par TestForge (generate_property_tests) pour {target}."""\n\n'
        "import pytest\n"
        "from hypothesis import given, settings\n"
        "from hypothesis import strategies as st\n\n"
        f"from {module} import {func}\n\n\n"
        f"{marks}@settings(max_examples={int(max_examples)}, deadline=None, derandomize=True)\n"
        f"@given({strategies})\n"
        f"def {fname}({params}):\n"
        f"    result = {func}({params})\n"
        f"{asserts}\n"
    )
    compile(code, "<generated>", "exec")
    return {"target": target, "test_name": fname, "invariants": invariants, "code": code}


# ================================================================ enregistrement MCP


def register(mcp: FastMCP) -> None:
    @mcp.tool(name="generate_boundary_values")
    def _bv(kind: str, min: float | str, max: float | str, step: float | None = None, name: str = "x") -> dict:
        """CONCEPTION — Analyse des valeurs limites (3 valeurs par borne : min-1, min, min+1, max-1, max, max+1).

        Utiliser QUAND une exigence fixe un intervalle (heures 0..60, taux 10..500, longueur de chaîne, dates) :
        les défauts se concentrent aux bornes (`>` au lieu de `>=`, off-by-one).
        NE PAS utiliser pour des valeurs discrètes sans ordre (utiliser generate_equivalence_classes) ni pour
        des combinaisons de règles (generate_decision_table).
        kind ∈ {int, float, string (bornes = longueurs), date (ISO)} ; step = pas (défaut 1 ou 0.01).
        Exemple : {"kind": "int", "min": 0, "max": 60, "name": "hours"} -> [-1, 0, 1, 59, 60, 61]
        """
        return generate_boundary_values(kind, min, max, step, name)

    @mcp.tool(name="generate_equivalence_classes")
    def _ec(name: str, type: str, min: float | None = None, max: float | None = None,
            values: list | None = None, partitions: list[dict] | None = None) -> dict:
        """CONCEPTION — Partitions d'équivalence : classes valides et invalides + un représentant par classe.

        Utiliser QUAND le domaine d'entrée se découpe en classes au comportement identique (ex. tranches
        d'ancienneté, type invalide, valeur manquante) pour réduire le nombre de cas (principe 2).
        NE PAS utiliser pour tester précisément les bornes (generate_boundary_values) ni plusieurs paramètres
        combinés (generate_pairwise).
        type ∈ {int, float, enum, string, bool} ; partitions = sous-intervalles valides [{name, min, max}].
        Exemple : {"name": "years", "type": "int", "min": 0, "max": 50,
                   "partitions": [{"name": "<2", "min": 0, "max": 1}, {"name": "2-4", "min": 2, "max": 4}]}
        """
        return generate_equivalence_classes(name, type, min, max, values, partitions)

    @mcp.tool(name="generate_decision_table")
    def _dt(conditions: list[dict], rules: list[dict], default_action: str = "none") -> dict:
        """CONCEPTION — Table de décision complète puis réduite (conditions indifférentes « - »).

        Utiliser QUAND l'exigence est une règle métier « si conditions alors action » combinant plusieurs
        conditions (ex. majoration selon heures > 40 et > 48 ; prime selon paliers). Détecte les combinaisons
        non couvertes par les règles et les conflits entre règles.
        NE PAS utiliser pour un simple intervalle numérique (generate_boundary_values).
        conditions = [{"name": str, "values": [...] (défaut [true, false])}] ;
        rules = [{"when": {cond: valeur}, "then": action}] (la 1re règle qui s'applique gagne).
        Exemple : {"conditions": [{"name": "over40"}, {"name": "over48"}],
                   "rules": [{"when": {"over40": false}, "then": "normal"},
                             {"when": {"over40": true, "over48": false}, "then": "maj25"},
                             {"when": {"over40": true, "over48": true}, "then": "maj50"}]}
        """
        return generate_decision_table(conditions, rules, default_action)

    @mcp.tool(name="generate_pairwise")
    def _pw(parameters: dict[str, list]) -> dict:
        """CONCEPTION — Jeu de combinaisons pairwise (toutes les paires de valeurs couvertes au moins une fois).

        Utiliser QUAND plusieurs paramètres indépendants (≥ 3) ont chacun quelques valeurs et que le produit
        cartésien est trop grand (principe 2 : tests exhaustifs impossibles).
        NE PAS utiliser avec 1 seul paramètre ni pour des règles métier dépendantes (generate_decision_table).
        Exemple : {"parameters": {"hours": [0, 40, 45, 60], "rate": [10, 20, 500], "years": [0, 2, 5, 10]}}
        """
        return generate_pairwise(parameters)

    @mcp.tool(name="generate_property_tests")
    def _pt(target: str, arguments: dict[str, dict], invariants: list[str], req_ids: list[str] | None = None,
            max_examples: int = 200) -> dict:
        """CONCEPTION — Tests de propriétés `hypothesis` à partir d'invariants (ex. net <= brut).

        Utiliser QUAND une exigence s'exprime comme une propriété vraie pour TOUTES les entrées valides
        (monotonie, bornes, cohérence entre champs) : explore beaucoup d'entrées automatiquement.
        NE PAS utiliser pour vérifier une valeur exacte attendue (utiliser write_test_suite avec des cas).
        arguments = {nom: {"type": "int|float|enum|bool", "min", "max", "values"}} ; invariants = expressions
        Python sur les arguments et `result` (appels autorisés : abs, round, min, max, len…).
        Renvoie le code ; l'écrire avec write_test_suite(property_code=...).
        Exemple : {"target": "payroll_service.payslip.payslip",
                   "arguments": {"hours": {"type": "float", "min": 0, "max": 60},
                                 "rate": {"type": "float", "min": 10, "max": 500},
                                 "years": {"type": "int", "min": 0, "max": 40}},
                   "invariants": ["result['net'] <= result['total_gross']"], "req_ids": ["REQ-010"]}
        """
        return generate_property_tests(target, arguments, invariants, req_ids, max_examples)
