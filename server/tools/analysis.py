"""Activité « Analyse des tests » : test statique des exigences (principe 3) et conditions de test.

Mode heuristique déterministe (lexique + règles). Aucun appel LLM : la reformulation est laissée à l'agent.
"""

from __future__ import annotations

import re
import unicodedata

from mcp.server.fastmcp import FastMCP

from server.models import Requirement, TestCondition, load_requirements, save_json

# terme vague -> question à poser au Product Owner
VAGUE_TERMS: dict[str, str] = {
    "rapide": "Quel temps de réponse maximal (en ms) et dans quelles conditions de charge ?",
    "rapidement": "Quel temps de réponse maximal (en ms) et dans quelles conditions de charge ?",
    "convenable": "Quel résultat précis est attendu ? Donner un critère vérifiable ou un exemple chiffré.",
    "approprie": "Quelle règle exacte (taux, seuils) faut-il appliquer ?",
    "appropriee": "Quelle règle exacte (taux, seuils) faut-il appliquer ?",
    "de facon appropriee": "Quelle règle exacte (taux, seuils) faut-il appliquer ?",
    "correctement": "Que signifie « correct » ? Quelle formule, quels cas particuliers, quel arrondi ?",
    "comme il faut": "Selon quelle règle ? Donner la formule ou des exemples de bulletins attendus.",
    "facile": "Comment mesurer la facilité (nombre d'étapes, temps de prise en main) ?",
    "facilement": "Comment mesurer la facilité (nombre d'étapes, temps de prise en main) ?",
    "efficace": "Quel indicateur mesurable d'efficacité ?",
    "adequat": "Quel critère précis d'adéquation ?",
    "suffisant": "Quel seuil minimal ?",
    "raisonnable": "Quelle valeur ou plage chiffrée ?",
    "optimal": "Selon quel critère et par rapport à quoi ?",
    "intuitif": "Comment vérifier l'intuitivité (test utilisateur, nombre d'erreurs) ?",
    "robuste": "Face à quelles entrées ou pannes, avec quel comportement attendu ?",
    "flexible": "Quelles variations doivent être supportées ?",
    "normalement": "Quels sont les cas « anormaux » et leur comportement ?",
    "generalement": "Quelles sont les exceptions à la règle ?",
    "si possible": "Est-ce obligatoire ou optionnel ? Que se passe-t-il sinon ?",
    "eventuellement": "Dans quels cas exactement ?",
    "bien": "Quel critère vérifiable remplace « bien » ?",
    "fast": "What maximum response time (ms)?",
    "quickly": "What maximum response time (ms)?",
    "appropriate": "Which exact rule applies?",
    "properly": "What does 'properly' mean? Give the formula or examples.",
    "user-friendly": "How is usability measured?",
    "easy": "How is ease of use measured?",
    "adequate": "What is the precise criterion?",
    "reasonable": "Which numeric value or range?",
}
INCOMPLETE = [r"\betc\b\.?", r"\.\.\.", r"…", r"\band so on\b", r"\bentre autres\b"]
ACTORS = r"\b(le système|le service|l'api|l'application|l'utilisateur|l'employé|le calcul|par une?|par le|par la)\b"
SEVERITY_PENALTY = {"critical": 35, "major": 20, "minor": 8}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c)).replace("’", "'")


def check_quality(text: str, req_id: str | None = None) -> dict:
    n = _norm(text)
    issues: list[dict] = []
    questions: list[str] = []

    def add(kind: str, severity: str, detail: str, question: str | None = None) -> None:
        issues.append({"type": kind, "severity": severity, "detail": detail})
        if question and question not in questions:
            questions.append(question)

    found = sorted({t for t in VAGUE_TERMS if re.search(rf"(?<![\w-]){re.escape(t)}(?![\w-])", n)},
                   key=len, reverse=True)
    kept: list[str] = []
    for t in found:  # « de facon appropriee » englobe « appropriee »
        if not any(t != k and t in k for k in kept):
            kept.append(t)
    for t in kept:
        add("vague_term", "major", f"terme vague « {t} » : non vérifiable tel quel", VAGUE_TERMS[t])
    for pat in INCOMPLETE:
        if re.search(pat, n):
            add("incomplete_list", "major", "énumération ouverte (« etc. », « ... ») : périmètre non défini",
                "Quelle est la liste exhaustive des cas à couvrir ?")
            break
    is_story = bool(re.search(r"\b(en tant qu|as an?\b)", n))
    has_number = bool(re.search(r"\d", n))
    if not has_number:
        add("not_measurable", "critical" if is_story or kept else "major",
            "aucune valeur chiffrée, seuil ou unité mesurable : impossible d'en déduire un oracle de test",
            "Quelles valeurs, seuils ou exemples chiffrés définissent le résultat attendu ?")
    if is_story:
        if not re.search(r"(critere|criteres) d'acceptation|acceptance criteria|etant donne|given .* when|"
                         r"quand .* alors", n):
            add("missing_acceptance_criteria", "critical", "user story sans critères d'acceptation",
                "Quels critères d'acceptation (exemples Étant donné / Quand / Alors) valident cette story ?")
        if not re.search(r"\b(afin de|pour que|so that)\b", n):
            add("missing_benefit", "minor", "bénéfice métier (« afin de ») absent")
    if re.search(r"\b(est|sont|sera|seront|doit etre|doivent etre)\s+\w+(e|es|ee|ees)\b", n) and not re.search(
            _norm(ACTORS), n) and not is_story:
        add("passive_no_actor", "minor", "tournure passive sans acteur : qui réalise l'action ?")
    periods = {p for p in ("semaine", "mois", "jour", "annee", "heure") if re.search(rf"\b{p}s?\b", n)}
    if is_story and "mois" in periods:
        add("context_mismatch_risk", "minor", "période « mois » : vérifier la cohérence avec la périodicité de "
            "paie du système (hebdomadaire ?)", "La paie est-elle calculée à la semaine ou au mois ?")
    penalty = sum(SEVERITY_PENALTY[i["severity"]] for i in issues)
    score = max(0, 100 - penalty)
    testable = score >= 70 and not any(i["severity"] == "critical" for i in issues) and not any(
        i["type"] == "vague_term" for i in issues)
    return {"req_id": req_id, "text": text, "score": score, "testable": testable,
            "verdict": "testable" if testable else "à clarifier avant de tester (principe 3 : tester tôt)",
            "issues": issues, "questions_for_product_owner": questions}


def check_requirement_quality(text: str | None = None, req_id: str | None = None) -> dict:
    reqs = load_requirements()
    if text:
        return check_quality(text, req_id)
    if req_id:
        for r in reqs:
            if r.id == req_id:
                return check_quality(r.text, r.id)
        raise ValueError(f"exigence inconnue : {req_id}")
    results = [check_quality(r.text, r.id) for r in reqs]
    flagged = [r for r in results if not r["testable"]]
    out = {"total": len(results), "flagged": [r["req_id"] for r in flagged],
           "details": [{k: r[k] for k in ("req_id", "score", "issues", "questions_for_product_owner")}
                       for r in flagged],
           "scores": {r["req_id"]: r["score"] for r in results}}
    save_json("requirement_quality.json", out)
    return out


# ============================================================ conditions de test

_NUM = r"(\d+(?:[.,]\d+)?)"
PRIO = {"critical": 1, "standard": 2, "low": 3}


def _f(x: str) -> float:
    return float(x.replace(",", "."))


def _conditions_for(r: Requirement) -> list[TestCondition]:
    n = _norm(r.text)
    conds: list[tuple[str, str]] = []
    for lo, hi in re.findall(rf"entre {_NUM} et {_NUM}", n):
        conds.append((f"valeurs aux bornes de l'intervalle [{_f(lo):g}, {_f(hi):g}] acceptées", "boundary"))
        conds.append((f"valeurs juste hors de [{_f(lo):g}, {_f(hi):g}] rejetées", "boundary"))
    for lo, hi in re.findall(rf"de la {_NUM}e a la {_NUM}e", n):
        conds.append((f"transition aux heures {_f(lo):g} et {_f(hi):g} (bornes de la tranche)", "boundary"))
    for v in re.findall(rf"(?:au-dela de|au dela de|plus de|a partir de|jusqu'a|premieres?) {_NUM}", n):
        conds.append((f"comportement juste avant / à / juste après le seuil {_f(v):g}", "boundary"))
    for v in re.findall(rf"{_NUM} premieres", n):
        conds.append((f"comportement juste avant / à / juste après le seuil {_f(v):g}", "boundary"))
    pcts = re.findall(rf"{_NUM} ?%", n)
    if len(pcts) >= 3:
        conds.append((f"une valeur représentative par tranche ({', '.join(p + ' %' for p in pcts)})", "equivalence"))
        conds.append(("combinaisons de paliers / tranches (règles « si … alors »)", "decision_table"))
    elif pcts:
        conds.append((f"calcul avec le taux {', '.join(p + ' %' for p in pcts)} sur un exemple chiffré", "example"))
    if re.search(r"plafon", n):
        conds.append(("montant sous, égal et au-dessus du plafond", "boundary"))
    if re.search(r"rejet|valueerror|invalide|422|refus", n):
        conds.append(("entrées invalides rejetées avec l'erreur prévue", "equivalence"))
    if re.search(r"nul|negati|vaut 0|est 0|egal a 0|0\.00 lorsque", n):
        conds.append(("valeur nulle / négative (cas particulier explicite)", "boundary"))
    if re.search(r"arrondi", n):
        conds.append(("arrondi d'une valeur exactement à mi-chemin (x,xx5)", "boundary"))
    if re.search(r"contient les champs|tous arrondis", n):
        conds.append(("présence et format de chaque champ du résultat", "example"))
    if re.search(r"net .* moins|egal au brut", n):
        conds.append(("relation entre montants (propriété : net <= brut total)", "property"))
    seen: set[str] = set()
    out = []
    for desc, tech in conds:
        if desc in seen:
            continue
        seen.add(desc)
        out.append(TestCondition(id=f"TCOND-{r.id[4:]}-{len(out) + 1}", req_id=r.id, description=desc,
                                 priority=PRIO[r.criticality], technique_hint=tech))
    return out


def extract_test_conditions(req_ids: list[str] | None = None) -> dict:
    reqs = load_requirements()
    if req_ids:
        unknown = set(req_ids) - {r.id for r in reqs}
        if unknown:
            raise ValueError(f"exigences inconnues : {sorted(unknown)}")
        reqs = [r for r in reqs if r.id in req_ids]
    conditions: list[TestCondition] = []
    blocked = []
    for r in reqs:
        q = check_quality(r.text, r.id)
        if not q["testable"]:
            blocked.append({"req_id": r.id, "reason": q["verdict"], "questions": q["questions_for_product_owner"]})
            continue
        cs = _conditions_for(r)
        if not cs:
            cs = [TestCondition(id=f"TCOND-{r.id[4:]}-1", req_id=r.id, priority=PRIO[r.criticality],
                                description="cas nominal décrit par l'exigence", technique_hint="example")]
        conditions += cs
    conditions.sort(key=lambda c: (c.priority, c.req_id, c.id))
    save_json("test_conditions.json", conditions)
    return {"n_conditions": len(conditions), "conditions": [c.model_dump() for c in conditions],
            "blocked_requirements": blocked,
            "requirements": {r.id: r.text for r in reqs if r.id not in {b["req_id"] for b in blocked}}}


# ======================================================================== MCP


def register(mcp: FastMCP) -> None:
    @mcp.tool(name="check_requirement_quality")
    def _q(text: str | None = None, req_id: str | None = None) -> dict:
        """ANALYSE (test statique, principe 3 « tester tôt ») — Qualité d'une exigence ou user story AVANT
        d'écrire du code ou des tests : termes vagues, énumérations ouvertes (« etc. »), absence de valeur
        mesurable, user story sans critères d'acceptation, passif sans acteur. Score 0-100, verdict et
        questions à poser au Product Owner.

        Utiliser QUAND on reçoit une nouvelle exigence / user story, ou avant extract_test_conditions.
        Sans argument : analyse toutes les exigences de requirements.md et liste celles à clarifier.
        NE PAS utiliser pour vérifier le code (c'est de la validation des besoins, pas de l'exécution).
        Exemple : {"text": "En tant qu'employé, je veux que mon salaire soit calculé correctement."}
                  ou {"req_id": "REQ-014"}
        """
        return check_requirement_quality(text, req_id)

    @mcp.tool(name="extract_test_conditions")
    def _c(req_ids: list[str] | None = None) -> dict:
        """ANALYSE — Déduit des conditions de test priorisées (chacune liée à un REQ-id, avec la technique de
        conception suggérée : boundary, equivalence, decision_table, property, example) à partir du texte des
        exigences. Les exigences non testables sont renvoyées dans blocked_requirements avec les questions.

        Utiliser QUAND une exigence est jugée testable et qu'il faut savoir QUOI tester avant de choisir les
        techniques de conception. Renvoie aussi le texte des exigences (source des oracles).
        NE PAS utiliser pour générer des valeurs concrètes (outils generate_*).
        Exemple : {"req_ids": ["REQ-004", "REQ-005"]} ou {} pour toutes
        """
        return extract_test_conditions(req_ids)
