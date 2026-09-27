# Prise en main

Ce guide explique comment configurer la plateforme, depuis un tenant vide jusqu'à un agent fonctionnel avec lequel les utilisateurs finaux peuvent discuter. Suivez à peu près cet ordre la première fois :

1. **[Secrets](/docs/admin/secrets)** : stockez les identifiants des systèmes à connecter (jeton Notion, clés AWS, jeton de bot Slack, etc.).
2. **[Connecteurs](/docs/admin/connectors)** : transformez un secret en une connexion nommée et réutilisable (un espace Notion précis, un compte S3, un entrepôt Snowflake).
3. **[Sources de connaissances](/docs/admin/knowledge-sources)** : pointez vers un contenu précis via un connecteur (une base de données Notion, un bucket S3, un dossier Google Drive) et synchronisez-le pour que les agents puissent y puiser.
4. **[Outils](/docs/admin/tools)** : déclarez toute action que les agents doivent pouvoir effectuer au-delà de la récupération, comme interroger Snowflake, exécuter du code, chercher sur le web, ou créer des tickets Jira.
5. **[Compétences](/docs/admin/skills)** (optionnel) : écrivez des procédures partagées et réutilisables que les agents peuvent suivre, en plus de ce que les outils et les connaissances offrent déjà.
6. **[Workflows](/docs/admin/workflows)** (optionnel) : construisez visuellement une procédure en plusieurs étapes, pour quand un agent doit suivre une séquence fixe au lieu de raisonner librement.
7. **[Modèles LLM](/docs/admin/llm-models)** : choisissez le profil de souveraineté (quels modèles sont autorisés) et le mode de traçage pour le tenant.
8. **[Agents](/docs/admin/manage-agents)** : créez l'agent lui-même. Choisissez un modèle, écrivez son prompt système, attachez les sources de connaissances, outils et workflow des étapes précédentes, puis publiez-le. Ou passez directement à un agent fonctionnel avec **[Modèles d'agents](/docs/admin/agent-templates)**, une configuration prête à l'emploi pour les rôles courants que vous pouvez ajuster ensuite.
9. **[Utilisateurs et authentification unique](/docs/admin/users-and-sso)** : invitez votre équipe et, si besoin, configurez le SSO pour qu'ils puissent se connecter avec votre fournisseur d'identité.
10. **[Paramètres de téléversement](/docs/admin/upload-settings)** : activez les téléversements de fichiers dans le chat et choisissez où les fichiers téléversés sont stockés.
11. **[Clés API d'agents](/docs/admin/api-keys)** (optionnel) : exposez un agent publié à des systèmes externes (bot Slack, pipeline CI, client MCP) via une clé API par agent.

Ces étapes n'ont pas besoin de se dérouler exactement dans cet ordre, sauf une dépendance stricte : un **Secret** doit exister avant de pouvoir créer un **Connecteur** de ce type, et un **Connecteur** doit exister avant de pouvoir créer une **Source de connaissances** ou un **Outil** Snowflake qui l'utilise.

Tout dans ce guide suppose que vous regardez la console admin, les pages sous la navigation de gauche une fois que vous avez cliqué sur « Admin » depuis la barre latérale du chat. Voir le [Guide utilisateur](/docs/user/getting-started) pour savoir comment les utilisateurs finaux interagissent avec les agents que vous construisez ici.

## Une fois en production

Quatre pages suivent un tenant en cours de fonctionnement plutôt que d'en configurer un : **[Utilisation](/docs/admin/usage)** (coût en crédits), **[Analytique](/docs/admin/analytics)** (adoption et qualité), **[État du système](/docs/admin/system-status)** (santé en direct de la synchronisation et des connecteurs), et **[Journal d'audit](/docs/admin/audit-log)** (qui a changé quoi). **[Notifications](/docs/admin/notifications)** envoie des annonces à votre équipe, et **[Assistance](/docs/admin/support)** est où les problèmes sont signalés et suivis.
