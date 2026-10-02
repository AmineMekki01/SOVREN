# Workflows

Un workflow est une procédure fixe, en plusieurs étapes, construite avec un éditeur de diagramme visuel. Utilisez-le quand un agent doit suivre une séquence d'étapes définie au lieu de raisonner librement sur quel outil utiliser ensuite. Les workflows sont construits de façon autonome sur cette page, puis attachés à un ou plusieurs agents.

![La liste des workflows, montrant le nom de chaque workflow et à combien d'agents il est assigné.](/docs-images/admin/workflows/01-list.jpg)

## Créer un workflow

1. Allez dans **Workflows** et cliquez sur **Nouveau workflow**.
2. Saisissez un slug (lettres minuscules, chiffres, `-` ou `_`, doit commencer par une lettre). Cela ouvre l'éditeur de workflow.

   ![La fenêtre « Nouveau workflow », qui ne demande qu'un slug avant d'ouvrir l'éditeur.](/docs-images/admin/workflows/02-new-workflow-modal.jpg)

3. Un nouveau workflow démarre avec un nœud d'entrée (requête et contexte) déjà connecté à un nœud de sortie (résultat). Construisez le reste de la séquence entre les deux sur le canevas.

## Types de nœuds

Un workflow est un diagramme de nœuds connectés. Les données circulent le long des flèches d'un nœud à l'autre. Cliquez sur **+ Ajouter un nœud** pour ajouter n'importe lequel des six types de nœuds ci-dessous. Deux autres (entrée et sortie) sont créés automatiquement et ne peuvent pas être ajoutés manuellement.

| Type de nœud | Ce qu'il fait | Configuration |
|---|---|---|
| **Entrée** *(automatique)* | Déclare les champs nommés que le workflow accepte au démarrage, par exemple `query`. Tout autre nœud peut les lire comme `input.<nom>`. | La liste des noms de champs et de leurs descriptions. |
| **Sortie** *(automatique)* | Choisit une valeur produite quelque part dans le workflow comme résultat final. | Une liste déroulante de chaque variable produite en amont. |
| **Agent** | Confie la tâche à l'un de vos agents déjà configurés, avec toute sa persona, ses outils et ses connaissances, plus des instructions que vous écrivez pour cette étape. C'est le type de nœud le plus capable, car il raisonne comme un agent complet, pas un simple appel. | Quel agent appeler, et un champ de texte pour les instructions décrivant ce qu'il doit faire à cette étape. |
| **Outil** | Appelle directement un outil enregistré (depuis le [catalogue d'outils](/docs/admin/tools)), en sautant tout raisonnement d'agent. Plus rapide et plus prévisible qu'un nœud Agent quand vous savez déjà exactement quel outil exécuter. | Quel outil appeler, ses valeurs d'entrée, et le nom sous lequel stocker sa sortie. |
| **HTTP** | Appelle une API externe. Utilisez ceci pour les systèmes sans type de connecteur intégré. | Méthode (GET, POST, PUT, PATCH, DELETE), URL, en-têtes, paramètres de requête, corps de requête, authentification (clé API, jeton bearer, ou authentification basique, référençant un [Secret](/docs/admin/secrets) stocké), et quels champs extraire de la réponse. |
| **Transformer** | Remodèle les données sans appel externe et sans LLM impliqué. Pur, rapide et gratuit. Utilisez-le pour extraire des champs de la sortie d'un nœud précédent ou combiner plusieurs valeurs en une seule. | Une ou plusieurs sorties nommées, chacune définie par une expression JMESPath (un petit langage de requête pour JSON) sur les variables en amont. |
| **Résumer** | Un seul appel LLM léger. Il rend un modèle de texte que vous écrivez à partir des variables en amont et renvoie la réponse du modèle. Plus économique et plus simple qu'un nœud Agent, mais sans outils ni persona : utilisez-le uniquement pour condenser ou reformuler du texte. | Un modèle d'instructions. |
| **Demander à l'utilisateur** | Met en pause toute l'exécution du workflow et pose une question à l'utilisateur final avant de continuer. Le statut de l'exécution devient « en pause » jusqu'à sa réponse, puis l'exécution reprend à partir de ce point avec sa réponse disponible comme sortie de ce nœud. | La question, et soit « texte » (réponse libre) soit « options » (une liste à choix multiples que vous définissez). |

Un workflow peut avoir au maximum 15 nœuds, sans compter les nœuds automatiques d'entrée et de sortie.

## Branchement avec des conditions

Le branchement se trouve sur les flèches entre les nœuds, pas sur les nœuds eux-mêmes. Cliquez sur une flèche pour lui ajouter une condition : choisissez quelle valeur en amont vérifier, un opérateur (`égal à`, `différent de`, `contient`, `ne contient pas`, `est vide`, `n'est pas vide`), et une valeur de comparaison. Une flèche sans condition se déclenche toujours. Une flèche conditionnelle ne transmet les données que lorsque sa condition correspond, c'est ainsi que vous construisez une branche de type si/sinon : donnez à deux flèches partant du même nœud des conditions opposées, et un seul chemin s'exécute.

## Envoyer un e-mail, avec validation humaine

L'outil **Envoyer un e-mail** (catégorie *Communication* dans le catalogue d'outils) envoie un e-mail via le service d'envoi de la plateforme. Pour l'utiliser dans un workflow :

1. Assignez **Envoyer un e-mail** à l'agent depuis son onglet Outils.
2. Ajoutez un nœud **Outil** et choisissez **Envoyer un e-mail**. Ses arguments apparaissent en lignes nommées (`to`, `subject`, `body`, `to_name` optionnel). Chaque champ accepte soit une variable choisie dans les suggestions (`input.recipient`, `draft.output`, ...), soit une valeur fixe saisie (`ops@acme.com`), soit un texte mélangeant les deux (`Rapport : {{draft.subject}}`).
3. Pour exiger une confirmation humaine avant tout envoi, placez un nœud **Demander à l'utilisateur** en amont avec des options comme *Envoyer / Annuler*, puis ajoutez une condition sur la flèche vers le nœud e-mail : `output` **égal à** `Send`. L'exécution se met en pause sur la question (qui peut contenir des variables, par ex. `Envoyer {{draft.subject}} à {{input.recipient}} ?`) et ne reprend que si l'utilisateur approuve.

Le nœud renvoie un objet JSON comme `{"sent": true}` ou `{"sent": false, "error": "..."}`, donc une flèche conditionnelle en aval peut réagir à un envoi échoué. Codes d'erreur : `email_not_configured` (aucun service d'envoi configuré), `invalid_recipient`, `empty_subject_or_body`, `content_too_large`, `provider_rejected`, et pour les outils liés à un connecteur `connector_not_found`, `connector_credentials_invalid` et `smtp_auth_failed` (connexion SMTP absente ou refusée, par exemple un compte Gmail sans mot de passe d'application).

### Envoyer depuis votre propre adresse

Par défaut, les e-mails partent sous l'expéditeur de la plateforme (`EMAIL_FROM`). Pour envoyer depuis votre propre compte :

1. Dans [Secrets](/docs/admin/secrets), créez un secret **SMTP Email** avec l'hôte du serveur mail, le port (465 pour SSL, sinon STARTTLS est utilisé), l'identifiant/mot de passe, et l'adresse d'expédition. Pour Gmail, l'identifiant est l'adresse complète et le mot de passe doit être un mot de passe d'application ; voir [Secrets](/docs/admin/secrets) pour le détail.
2. Dans [Connecteurs](/docs/admin/connectors), créez un connecteur **SMTP Email** pointant vers ce secret.
3. Dans le [catalogue d'outils](/docs/admin/tools), modifiez l'outil **Envoyer un e-mail** (ou créez-en un second) et sélectionnez le connecteur SMTP. Laissez vide pour garder le service de la plateforme.

Un outil lié à un connecteur envoie toujours via ce compte ; l'appelant ne peut jamais choisir un autre expéditeur à l'exécution.

## Lire et écrire des fichiers dans S3

Les trois outils S3 (`s3_list_objects`, `s3_get_object`, `s3_put_object` dans le [catalogue d'outils](/docs/admin/tools)) permettent à un workflow de parcourir, lire et écrire des objets à l'intérieur du bucket et des préfixes autorisés d'un connecteur. Une recette typique : un nœud Agent rédige un rapport, puis un nœud Outil exécute `s3_put_object` avec `key` saisie en fixe (`exports/weekly.md`) ou construite depuis les entrées (`exports/{{input.week}}.md`) et `content` mappé sur la sortie du rapport.

Chacun renvoie un objet JSON avec `ok` plus le résultat (`objects`, `content`/`etag`) ou un `error` : `connector_not_found`, `connector_credentials_invalid`, `bucket_not_configured` (ni le connecteur ni l'outil ne nomme de bucket), `bucket_scope_conflict` (le bucket de l'outil diffère de celui du connecteur), `key_not_allowed` (hors des préfixes autorisés du connecteur), `not_found`, `empty_content`, `too_large`, `invalid_key`, `access_denied`, `s3_error`. Une flèche conditionnelle peut brancher sur `ok` ou un code d'erreur précis.

## Autres contrôles de la barre d'outils

- **Brancher** : un raccourci qui ajoute un second nœud Agent lisant la sortie du nœud actuellement sélectionné, positionné en dessous. Utile pour démarrer rapidement un second chemin depuis un nœud. Cela n'ajoute pas de condition par lui-même ; ajoutez-en une sur la flèche ensuite si vous voulez qu'elle soit conditionnelle.
- **Réorganiser** : purement cosmétique. Cela replace chaque nœud selon une grille automatique. Aucun effet sur la logique.
- **YAML** : la même structure de nœuds et de flèches sous forme de YAML brut, modifiable directement. Les changements ici et sur le canevas restent synchronisés.
- **Test** : exécute le workflow avec des données d'exemple pour voir ce que chaque nœud produit, sans le publier.

## Exemple : Départ d'un employé

Voici un vrai workflow de cet environnement, montrant cinq des six types de nœuds ajoutables plus une flèche conditionnelle :

![L'éditeur visuel de workflow : un diagramme de nœuds connectés avec entrées et sorties, plus les contrôles Modifier/YAML/Test et un bouton Publier.](/docs-images/admin/workflows/03-editor-canvas.jpg)

1. **Récupérer la fiche employé** (nœud HTTP) : recherche le service de l'employé partant depuis une API interne, en utilisant l'ID employé de l'entrée.
2. **Checklist de départ RH** (nœud Agent) : un agent spécialiste RH lit le service et produit la checklist de départ correcte pour ce service.
3. **Planifier la récupération du matériel** (nœud HTTP) : si un retour de matériel est requis, appelle une API interne pour planifier une récupération et renvoie un `pickup_id`. Cette flèche ne se déclenche que quand la réponse de la checklist est égale à « Yes », c'est la branche conditionnelle en action.
4. **Demander : retour de matériel** et **Demander : note du manager** (deux nœuds Demander à l'utilisateur) : mettent l'exécution en pause pour recueillir une confirmation de l'IT et une note de clôture du manager de l'employé.
5. **Combiner les notes** (nœud Transformer) : réunit la checklist, la note du manager et le statut du matériel en une seule valeur structurée, sans appel LLM nécessaire pour cette étape.
6. **Résumé final** (nœud Résumer) : transforme les notes combinées en un résumé court et lisible, qui devient la sortie du workflow.

Ce schéma, « rassembler des données, appeler un agent pour raisonner dessus, brancher selon le résultat, demander à un humain si besoin, puis résumer », est un motif courant qu'il vaut la peine de réutiliser pour d'autres processus d'approbation ou de type checklist.

## Nœuds Outil et outils MCP

Un nœud Outil peut exécuter n'importe quel outil du catalogue, y compris les outils importés d'un **[connecteur MCP](/docs/admin/connectors)**. Pour un outil MCP importé, les entrées nommées du nœud correspondent aux propriétés du schéma déclaré par l'outil distant ; les valeurs sont vérifiées contre ce schéma (avec conversion JSON uniquement pour les propriétés déclarées nombre, booléen, objet ou tableau) avant l'appel au serveur distant. Le résultat est une enveloppe JSON : `ok` avec des blocs `content` texte et un `structured_content` optionnel, ou `ok: false` avec un code d'erreur stable. Les erreurs d'un outil distant apparaissent comme `ok: false`, pas comme un plantage du workflow, ce qui permet de brancher dessus.

## Modification

L'éditeur a deux onglets : **Aperçu** (nom, interrupteur activé ou désactivé) et **Workflow** (le canevas du diagramme lui-même). Les changements sont enregistrés comme un **brouillon**. Utilisez **Enregistrer le brouillon** pour conserver sans publier, ou **Abandonner le brouillon** pour jeter les changements non publiés. Le panneau **Versions** permet de consulter et de revenir à une version publiée précédente, de la même façon que le versionnage des agents fonctionne.

## Attacher à un agent

Un workflow n'est utilisé par rien tant qu'il n'est pas attaché. Ouvrez l'agent qui doit l'utiliser, allez dans son onglet **Workflow**, cherchez dans le catalogue de workflows, et cliquez sur **Attacher**. Depuis ce même onglet, vous pouvez cliquer sur **Ouvrir** plus tard pour revenir directement dans l'éditeur.

## Suppression

L'icône corbeille sur la liste des workflows vous avertit si des agents y sont encore attachés, affiché comme un nombre d'agents assignés, et exige une confirmation **Forcer la suppression** dans ce cas. Détachez-le de ces agents d'abord si vous ne voulez pas forcer.

## Étape suivante

Attachez le workflow à un **[Agent](/docs/admin/manage-agents)** depuis l'onglet Workflow de cet agent.
