# Outils

Un outil est une action qu'un agent peut effectuer au-delà de la récupération de connaissances : exécuter une requête Snowflake, exécuter du code, chercher sur le web, créer un ticket Jira, et ainsi de suite. Cette page sert à enregistrer et gérer les définitions d'outils. Vous attachez un outil à un agent précis depuis l'onglet **Outils** de cet agent, ou en appelez un directement depuis un [Workflow](/docs/admin/workflows) via un nœud Outil.

![Le catalogue d'outils, montrant les outils enregistrés avec leur slug de handler et leur statut lecture seule/écriture de données.](/docs-images/admin/tools/01-list.jpg)

## Créer un outil

1. Allez dans **Outils** et cliquez sur **Nouvel outil**. Cela ouvre un éditeur en ligne, pas une fenêtre séparée.
2. Renseignez Slug, Nom, Description, et choisissez un **Handler** dans la liste déroulante. Voir le tableau des handlers ci-dessous pour ce que fait chacun.
3. Optionnellement, définissez une **Catégorie** en texte libre (utilisée pour le regroupement et la recherche) et une case à cocher **Lecture seule**. Lecture seule indique si l'outil peut seulement lire des données ou aussi en écrire ou en modifier. Ceci est affiché aux admins qui examinent ce qu'un agent est capable de faire.

   ![L'éditeur « Nouvel outil » avec Slug, Nom, Description et Handler remplis.](/docs-images/admin/tools/02-new-tool-form.jpg)

4. Cliquez sur **Enregistrer l'outil**.

## Types de handlers

Le handler que vous choisissez détermine ce que l'outil fait réellement quand un agent l'appelle. Voici la liste complète :

| Handler | Nom | Ce qu'il fait | Lecture seule | Configuration supplémentaire |
|---|---|---|---|---|
| `web_search` | Recherche web | Cherche sur le web des informations publiques actuelles. | Oui | Aucune. |
| `execute_code` | Exécuter du code d'analyse | Exécute du code isolé pour l'analyse de données et les graphiques, en utilisant le bac à sable décrit dans l'architecture de la plateforme. | Oui | Aucune. |
| `snowflake_query` | Interroger Snowflake | Exécute une requête en direct, en lecture seule, sur vos données Snowflake. Seules les instructions `SELECT` sont autorisées. | Oui | **Obligatoire** : choisissez un [connecteur](/docs/admin/connectors) de type Snowflake, et listez les Tables autorisées (séparées par des virgules) que cet outil a le droit d'interroger. |
| `create_jira_ticket` | Créer un ticket Jira | Crée un ticket Jira pour un problème signalé. | Non, celui-ci écrit des données | Rien affiché dans ce formulaire. Il utilise automatiquement le [connecteur](/docs/admin/connectors) Jira configuré pour votre tenant. |
| `get_my_jira_tickets` | Lister mes tickets Jira | Liste les tickets Jira de l'utilisateur actuel. | Oui | Même connecteur Jira automatique que ci-dessus. |
| `get_jira_ticket` | Rechercher un ticket Jira | Recherche un ticket Jira précis appartenant à l'utilisateur actuel. | Oui | Même connecteur Jira automatique que ci-dessus. |
| `send_email` | Envoyer un e-mail | Envoie un e-mail à un destinataire (`to`, `subject`, `body`, `to_name` optionnel). | Non, celui-ci envoie des e-mails | Optionnel : choisissez un [connecteur](/docs/admin/connectors) de type SMTP pour envoyer depuis votre propre compte mail. Vide signifie que le service de la plateforme est utilisé. Voir [Workflows](/docs/admin/workflows) pour la recette avec validation. |
| `s3_list_objects` | Lister les objets S3 | Liste les objets du bucket du connecteur, filtrés par `prefix` (maximum 500 clés, avec un indicateur `truncated`). | Oui | **Obligatoire** : choisissez un [connecteur](/docs/admin/connectors) de type S3 configuré avec un bucket (et des préfixes autorisés optionnels). |
| `s3_get_object` | Lire un objet S3 | Lit une clé `key` en texte UTF-8 (plafonné à 256 Ko, avec un indicateur `truncated` au-delà) ; les objets binaires renvoient uniquement leurs métadonnées, jamais leurs octets dans la conversation. | Oui | Même connecteur S3 obligatoire. Argument `max_chars` optionnel. |
| `s3_put_object` | Écrire un objet S3 | Écrit un `content` texte (jusqu'à 1 Mo) sur une clé `key`, avec un `content_type` optionnel. | Non, celui-ci écrit des données | Même connecteur S3 obligatoire. Il n'existe volontairement aucun outil de suppression. |

Les trois handlers Jira n'affichent pas de champ connecteur dans le formulaire. C'est différent de `snowflake_query`, qui exige d'en choisir un explicitement. Si vous avez exactement un connecteur Jira configuré, ce n'est pas un problème : l'outil l'utilise automatiquement. Si vous avez un jour besoin de plus d'une connexion Jira, enregistrez la seconde comme son propre connecteur et gardez à l'esprit que tous les outils Jira se résolvent actuellement vers un seul connecteur par tenant, pas un choisi.

## Modifier, chercher, supprimer

Les outils s'affichent comme une grille de cartes avec recherche. La recherche porte sur le nom, le slug, la description ou la catégorie. L'icône crayon rouvre l'éditeur pré-rempli. L'icône corbeille supprime après une confirmation.

## Attacher un outil à un agent

Cette page ne fait que définir des outils. Elle ne les attache à rien. Pour donner à un agent l'accès à un outil, ouvrez cet agent (voir **[Agents](/docs/admin/manage-agents)**) et utilisez son onglet **Outils**, qui a son propre sélecteur avec recherche sur ce catalogue.

## Exemple : un outil Snowflake restreint

C'est le type d'outil le plus couramment configuré, car il a besoin d'une vraie restriction de sécurité.

1. Créez un [Secret](/docs/admin/secrets) Snowflake avec des identifiants pour un utilisateur de service ayant un accès en lecture aux tables que vous voulez exposer.
2. Créez un [Connecteur](/docs/admin/connectors) Snowflake utilisant ce secret, et définissez son propre Rôle, Entrepôt, Base de données, et Schémas autorisés.
3. Sur cette page, cliquez sur **Nouvel outil**, nommez-le par exemple `query-company-revenue`, et réglez le Handler sur `snowflake_query`.

   ![Avec le Handler réglé sur Interroger Snowflake, les champs supplémentaires Connecteur et Tables autorisées apparaissent.](/docs-images/admin/tools/03-snowflake-handler-fields.jpg)

4. Choisissez le connecteur de l'étape 2, et réglez Tables autorisées exactement sur les tables que cet outil doit pouvoir lire, par exemple `REVENUE, REGIONS`. Excluez tout ce qui est sensible même si les permissions du connecteur le permettraient techniquement. Ce champ est la dernière couche, la plus précise, de contrôle d'accès.
5. Enregistrez, puis attachez l'outil à l'onglet Outils d'un agent pour qu'il puisse réellement être appelé.

Le résultat est un outil qu'un agent peut utiliser pour répondre à de vraies questions métier à partir de données en direct, sans que cet agent (ou la personne qui l'interroge) ne voie jamais un identifiant de base de données brut, et sans qu'il puisse interroger quoi que ce soit en dehors des tables listées.

## Exemple : un outil S3 restreint

Les trois handlers `s3_*` partagent le même modèle : la portée peut vivre sur le connecteur, sur l'outil, ou les deux, et l'outil ne nomme que des clés à l'intérieur de la portée résolue.

1. Créez un [Secret](/docs/admin/secrets) S3 avec des identifiants. Astuce : une connexion en lecture seule est simplement un secret dont la politique IAM n'a que `s3:Get*`/`s3:List*`. Si quelqu'un lie ensuite l'outil d'écriture, AWS refuse lui-même avec AccessDenied.
2. Créez un [Connecteur](/docs/admin/connectors) S3 utilisant ce secret. Vous pouvez y définir **Bucket** et **Préfixes autorisés**, qui bornent alors tous les outils liés à ce connecteur. Un connecteur qui ne contient que des identifiants (par exemple celui déjà utilisé pour les téléversements) fonctionne aussi : chaque outil nomme alors son propre bucket à l'étape suivante.
3. Sur cette page, créez un outil par opération à exposer : `s3_list_objects`, `s3_get_object`, `s3_put_object`, chacun lié à ce connecteur. L'éditeur affiche les champs **Bucket** et **Préfixes autorisés** ; utilisez-les pour restreindre à l'intérieur de la portée du connecteur (ou pour définir la portée quand le connecteur n'en épingle aucune). Un bucket en conflit avec celui du connecteur est refusé à l'enregistrement. Chaque clé doit se situer dans les préfixes résolus ; `..`, les chemins absolus et les antislashs sont rejetés, et un préfixe de liste hors de l'ensemble autorisé renvoie `key_not_allowed` au lieu de laisser fuiter les noms voisins.

La recette workflow : un nœud Agent rédige un rapport, un nœud Outil exécute `s3_put_object` avec `key` en valeur fixe ou `{{input.name}}` et `content` mappé depuis la sortie du rapport.

## Outils MCP importés

Les outils avec le handler `mcp_tool` ne se créent pas sur cette page. Ils proviennent d'un **[connecteur MCP](/docs/admin/connectors)** via son action **Découvrir les outils**, où vous sélectionnez les outils distants et confirmez qu'ils viennent d'un serveur non vérifié. Chaque outil importé est épinglé au connecteur, au nom distant exact et à une empreinte des schémas vus à l'import.

Sur cette page, vous pouvez renommer un outil importé, modifier sa description et sa catégorie, ou le désactiver avec la case **Activé**. Le connecteur lié, le nom distant et le schéma figé sont immuables et sont préservés lors de l'édition. Pour en changer, supprimez l'outil et réimportez-le depuis le connecteur ; si le serveur a modifié le schéma, la réimportation renvoie un conflit pour que le changement soit revu plutôt qu'écrasé.

Quand un agent appelle un outil MCP importé, les arguments sont validés contre le schéma importé avant tout envoi, et le résultat revient sous forme d'enveloppe JSON (`ok` avec des blocs de texte et un `structured_content` optionnel). Les résultats binaires image ou audio sont omis et signalés comme tels. Les erreurs d'outil et les échecs renvoient `ok: false` avec un code d'erreur stable, pas une erreur de plateforme.

## Étape suivante

Une fois vos outils créés, construisez soit un **[Workflow](/docs/admin/workflows)** qui les utilise dans une séquence fixe, soit attachez-les directement à un **[Agent](/docs/admin/manage-agents)** pour un usage libre.
