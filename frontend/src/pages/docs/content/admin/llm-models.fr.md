# Modèles LLM

Cette page contrôle la politique de modèles à l'échelle du tenant : quels modèles sont autorisés, et comment les conversations sont tracées. Ce n'est pas ici que vous choisissez le modèle d'un agent précis. Cela se fait individuellement lors de la création ou de la modification d'un [agent](/docs/admin/manage-agents).

## Onglet Paramètres

- **Profil de souveraineté** : choisissez entre `eu_sovereign` (garantie de résidence des données la plus stricte) et `frontier_eu_resident` (accès à plus de modèles, tout en restant résident UE). Chaque option montre exactement quels modèles elle rend disponibles. Choisir `frontier_eu_resident` révèle une case à cocher supplémentaire pour aussi inclure l'ensemble de modèles souverains en plus.
- **Modèle d'embedding** : affiché en lecture seule pour référence (quel modèle et quelle dimensionnalité sont utilisés pour les embeddings de récupération). Non configurable depuis ici.

![L'onglet Paramètres : options de profil de souveraineté (EU Sovereign vs. Frontier EU-resident) et l'encart d'information en lecture seule sur le modèle d'embedding.](/docs-images/admin/llm-models/01-settings-tab.jpg)

- **Capture de trace** : contrôle quelle part d'une conversation est enregistrée dans la pile d'observabilité et de traçage. Les options sont `full`, `masked` (masque le contenu sensible), ou `off`. `full` est la valeur par défaut.

Cliquez sur **Enregistrer les paramètres** pour appliquer les changements.

## Vos points de terminaison de modèles

Les administrateurs du tenant peuvent connecter un point de terminaison de modèle géré par leur organisation. Il doit exposer l'API compatible OpenAI, être accessible par Sovren en HTTPS public sur le port 443 et ne résoudre que vers des adresses IP publiques. Saisissez l'URL `/v1` et la clé API ; celle-ci est chiffrée lors de son stockage. Le point de terminaison reçoit les prompts envoyés aux agents qui utilisent ses modèles.

Après l'enregistrement, cliquez sur **Tester** pour vérifier la connexion et afficher les ID de modèles renvoyés par le point de terminaison. Choisissez un modèle, indiquez son nom affiché et sa fenêtre de contexte, puis cliquez sur **Ajouter le modèle**. Il apparaîtra dans le sélecteur de modèles lors de la création ou de la modification d'un agent. Utilisez de nouveau **Tester** pour actualiser la liste, ou supprimez la connexion pour retirer ses modèles des paramètres des agents.

Le service Sovren hébergé ne peut pas accéder aux points de terminaison sur un réseau privé ou un ordinateur portable. Ils nécessitent une passerelle publique ou un proxy HTTPS géré par le client.

Les modèles gérés par le client constituent un choix explicite du tenant, en dehors du catalogue de souveraineté des modèles hébergés par Sovren. Le client est responsable de la région d'hébergement du point de terminaison, des conditions de traitement des données et de la conformité réglementaire.

## Onglet Guide

Un tableau de référence en lecture seule de chaque modèle disponible pour le tenant : juridiction, fenêtre de contexte, sortie maximale, et coût en crédits à chaque profondeur de raisonnement (Rapide, Intermédiaire, Approfondi ; voir le [Guide utilisateur](/docs/user/getting-started) pour ce que cela signifie dans le chat). Une case à cocher permet d'inclure ou non le coût de recherche web dans les colonnes de coût affichées. Les modèles exclus par le profil de souveraineté actuel sont affichés grisés avec un badge « Non sélectionnable », plutôt que masqués. Cela permet de voir ce que changer de profil débloquerait.

![Le tableau de référence en lecture seule de l'onglet Guide, avec juridiction, fenêtre de contexte et coûts en crédits par profondeur.](/docs-images/admin/llm-models/02-guide-tab.jpg)

## Étape suivante

Un profil de souveraineté choisi, allez créer ou modifier un **[Agent](/docs/admin/manage-agents)** et choisissez son modèle précis dans la liste désormais filtrée.
