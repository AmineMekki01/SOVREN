# Modèles d'agents

Les modèles offrent un chemin plus rapide vers un agent fonctionnel que de tout construire de zéro. Chaque modèle est une configuration prête à l'emploi (modèle, prompt système, outils, et parfois un workflow) pour un rôle courant comme un assistant finance ou un bot de support informatique. Déployer un modèle crée un vrai agent modifiable, exactement comme un agent construit à la main depuis **[Agents](/docs/admin/manage-agents)**.

## Parcourir les modèles

La page affiche une grille de cartes de modèles, chacune avec un nom, une description et des tags (par exemple `finance`, `it`, `support`). Cliquez sur une carte pour ouvrir son aperçu.

## Aperçu d'un modèle

Le panneau d'aperçu montre ce que le modèle contient réellement avant de le déployer :

- **Modèle (LLM)** : le LLM que l'agent déployé utilisera.
- **Outils** : les outils que le modèle attache (voir **[Outils](/docs/admin/tools)**).
- **Connaissances** : combien de sources de connaissances il s'attend à connecter.
- **Workflows** : s'il vient avec un workflow attaché.
- Si le modèle active le **routage** ou l'**orchestration** (voir l'onglet Agent à agent dans **[Agents](/docs/admin/manage-agents)**).

## Dépendances

Certains modèles ont besoin d'une configuration préalable pour fonctionner correctement. L'aperçu le signale directement :

- Un modèle qui inclut l'outil `create_jira_ticket` nécessite un [connecteur](/docs/admin/connectors) Jira déjà configuré pour votre tenant. S'il n'en existe aucun, un avertissement s'affiche et l'outil Jira de l'agent déployé ne fonctionnera pas tant que vous n'en ajoutez pas un.
- Un modèle pour un **type d'agent singleton** (Recherche approfondie, Juridique, ou Analyse de données, une seule instance par tenant) affiche un avertissement si ce type d'agent est déjà déployé, et verrouille le champ slug pour empêcher la création d'un doublon en conflit.
- Si le slug saisi appartient déjà à un agent existant, le formulaire bloque le déploiement tant que vous n'en choisissez pas un autre.

## Déployer un modèle

1. Cliquez sur une carte de modèle pour ouvrir l'aperçu.
2. Renseignez le **Slug** (verrouillé à une valeur fixe pour les types d'agent singleton), le **Nom** et la **Description**. Ces valeurs reprennent par défaut celles du modèle mais peuvent être modifiées.
3. Cliquez sur **Ajouter l'agent**. Cela crée l'agent et vous redirige vers son panneau de configuration dans **[Agents](/docs/admin/manage-agents)**, où vous pouvez tout ajuster avant de publier.

## Étape suivante

Un modèle déployé est un brouillon comme n'importe quel autre agent. Vérifiez-le dans **[Agents](/docs/admin/manage-agents)**, connectez les connaissances nécessaires, puis publiez-le.
