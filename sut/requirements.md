# Exigences — payroll-service (paie hebdomadaire)

Format : une exigence par ligne, `REQ-xxx: texte` (ou `US-xxx:` pour une user story).
Criticité entre crochets : [critical], [standard] ou [low].

REQ-001: [critical] Le nombre d'heures travaillées dans la semaine doit être compris entre 0 et 60 inclus ; toute valeur hors de cet intervalle est rejetée par une ValueError.
REQ-002: [critical] Le taux horaire doit être compris entre 10.00 et 500.00 inclus (10.00 = salaire minimum) ; toute valeur hors de cet intervalle est rejetée par une ValueError.
REQ-003: [critical] Les 40 premières heures sont payées au taux horaire normal.
REQ-004: [critical] Les heures de la 41e à la 48e sont des heures supplémentaires majorées de 25 % (taux x 1.25).
REQ-005: [critical] Les heures au-delà de 48 sont majorées de 50 % (taux x 1.50).
REQ-006: [standard] La prime d'ancienneté est de 0 % avant 2 ans, 2 % de 2 à moins de 5 ans, 5 % de 5 à moins de 10 ans et 10 % à partir de 10 ans ; une ancienneté négative est rejetée par une ValueError.
REQ-007: [critical] Les cotisations sociales sont égales à 9.18 % du brut total (brut + prime), l'assiette étant plafonnée à 2000.00.
REQ-008: [critical] L'impôt est progressif par tranches marginales : 0 % jusqu'à 500, 15 % de 500 à 1000, 25 % de 1000 à 2000, 35 % au-delà de 2000 ; un revenu imposable nul ou négatif donne un impôt de 0.
REQ-009: [standard] Tous les montants sont arrondis au centime, la moitié étant arrondie vers le haut (0.125 donne 0.13).
REQ-010: [critical] Le salaire net est égal au brut total moins les cotisations moins l'impôt, l'impôt étant calculé sur le brut total diminué des cotisations.
REQ-011: [standard] Le net horaire effectif est égal au net divisé par le nombre d'heures, et vaut 0.00 lorsque le nombre d'heures est 0.
REQ-012: [standard] Le bulletin de paie contient les champs base_gross, bonus, total_gross, contributions, taxable, income_tax, net et net_hourly, tous arrondis au centime.
REQ-013: [low] L'API HTTP POST /payslip renvoie le bulletin de paie en JSON et répond 422 lorsque l'entrée est invalide.
REQ-014: [low] Le calcul doit être rapide et donner un résultat convenable pour l'utilisateur.
REQ-015: [standard] Les heures de nuit et du week-end sont majorées de façon appropriée, etc.
US-001: [critical] En tant qu'employé, je veux que mon salaire soit calculé correctement à la fin du mois afin d'être payé comme il faut.
