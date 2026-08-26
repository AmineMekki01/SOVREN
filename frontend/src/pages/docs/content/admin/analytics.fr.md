# Analytique

Alors que **[Utilisation](/docs/admin/usage)** suit le coût, Analytique suit la qualité et l'adoption : un agent est-il réellement utilisé, est-il bon, est-il fiable. Choisissez une fenêtre temporelle (7, 14, 30 ou 90 jours) en haut ; chaque graphique et tableau ci-dessous l'utilise.

## Statistiques résumées

Quatre totaux pour tout le tenant sur la période sélectionnée : messages totaux, nombre d'agents, crédits totaux et utilisateurs totaux.

## Classement des agents

Une ligne par agent, classée par **Score d'adoption**, du plus élevé au plus bas :

| Colonne | Signification |
|---|---|
| Score d'adoption | De 0 à 100. Voir la formule ci-dessous. Affiché comme une étiquette colorée : vert (70+), ambre (40 à 69), rouge (moins de 40). |
| Taux positif | Pourcentage de pouces levés parmi tous les retours laissés sur les réponses de cet agent. |
| Taux d'erreur | Pourcentage d'échanges terminés par une erreur. |
| Rétention | Pourcentage d'utilisateurs ayant essayé cet agent et étant revenus l'utiliser une semaine plus tard. |
| Crédits | Total des crédits consommés par cet agent sur la période. |
| Modèle principal | Le modèle le plus utilisé par cet agent. |

### La formule du score d'adoption

Le score d'adoption est 60 % de **portée** (le pourcentage des utilisateurs actifs de votre tenant qui ont essayé cet agent) plus 40 % de **rétention à 1 semaine** (parmi ceux qui l'ont essayé, le pourcentage revenu une semaine plus tard). Pour un agent tout juste créé, sans cohorte assez ancienne pour mesurer la rétention, le score se replie sur la portée seule plutôt que de compter la moitié manquante comme zéro. Survolez le score pour voir les chiffres exacts derrière.

## Graphiques

Quatre séries temporelles, chacune décomposée par agent pour pouvoir comparer les agents sur le même graphique :

- **Adoption** : utilisateurs actifs par jour.
- **Retours** : taux de pouces levés par jour.
- **Erreurs** : taux d'erreur par jour.
- **Rétention** : pourcentage de chaque cohorte hebdomadaire encore active, par semaines depuis la première utilisation.

## Étape suivante

Pour les chiffres de coût sous-jacents plutôt que la qualité, voir **[Utilisation](/docs/admin/usage)**.
