"""Prompts MCP : scénarios de travail prêts à l'emploi pour un agent client."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP


def register(mcp: FastMCP) -> None:
    @mcp.prompt(name="full_test_cycle")
    def full_test_cycle(sut_path: str = "sut/work", profile: str = "standard") -> str:
        """Cycle de test complet selon le processus ISTQB."""
        return (
            f"Mène un cycle de test complet sur {sut_path} avec le profil {profile}, en suivant le processus du "
            "cours : 1) planification : assess_risk ; 2) analyse : check_requirement_quality puis "
            "extract_test_conditions (arrête-toi sur les exigences ambiguës et liste les questions au Product "
            "Owner) ; 3) conception : choisis les techniques generate_* adaptées à chaque condition ; "
            "4) implémentation : write_test_suite ; 5) exécution : run_tests puis triage_failure sur chaque échec ; "
            "6) évaluation : run_coverage, mutation_score (boucle sur les survivants, 3 fois max), "
            "traceability_matrix, exit_criteria_check ; 7) clôture : root_cause_5whys pour les vrais défauts et "
            "generate_report. Ne modifie jamais le code du SUT. N'écris jamais que le logiciel est correct."
        )

    @mcp.prompt(name="retest_after_fix")
    def retest_after_fix(defect_id: str) -> str:
        """Test de confirmation puis de régression après un correctif."""
        return (
            f"Le défaut {defect_id} a été corrigé. 1) confirm_fix(defect_id='{defect_id}') ; 2) si confirmé, "
            "run_regression (HEAD~1..HEAD) pour vérifier les seuls tests impactés et distinguer régressions et "
            "échecs préexistants ; 3) traceability_matrix ; 4) exit_criteria_check. Résume le verdict."
        )

    @mcp.prompt(name="release_readiness")
    def release_readiness(profile: str = "standard") -> str:
        """Décision de livraison GO / NO-GO."""
        return (
            f"On doit décider si on livre (profil {profile}). Lance run_tests, run_coverage, mutation_score, "
            "traceability_matrix puis exit_criteria_check et generate_report. Donne la décision GO/NO-GO, les "
            "critères non atteints et le risque résiduel (principe 1 : pas d'affirmation d'absence de défaut)."
        )
