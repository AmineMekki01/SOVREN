# Agents

Un agent est ce avec quoi les utilisateurs finaux discutent réellement. C'est une configuration nommée : modèle, prompt système, connaissances, outils, workflow et comportement de routage, que vous modifiez comme un **brouillon** puis **publiez** quand elle est prête. La publication conserve un historique des versions vers lequel vous pouvez revenir.

![La liste des agents, montrant le modèle, les connaissances, les outils et le statut de publication de chaque agent.](/docs-images/admin/agents/01-list.jpg)

## Créer un agent

Construisez-en un de zéro ici, ou partez d'une configuration prête à l'emploi dans **[Modèles d'agents](/docs/admin/agent-templates)** et ajustez-la ensuite.

1. Allez dans **Agents** et cliquez sur **Créer un agent**.
2. Renseignez Slug (verrouillé une fois créé), Nom, Description, Propriétaire (vous par défaut), un **Modèle LLM** (regroupé par fournisseur, filtré par le [profil de souveraineté](/docs/admin/llm-models) du tenant), et un **Prompt système**.

   ![Le panneau Créer un agent : Slug, Nom, Description, Propriétaire, Modèle LLM et Prompt système.](/docs-images/admin/agents/02-create-form.jpg)

3. Cliquez sur **Créer un agent**. Cela ouvre le panneau de configuration de l'agent.

## Configurer un agent

La barre latérale du panneau de configuration est organisée en quatre groupes :

**Définir**
- **Aperçu** : nom, description, propriétaire, modèle, type d'agent (Standard, Recherche approfondie, Analyse de données, ou Juridique ; chaque type a sa propre configuration supplémentaire, par exemple des limites d'itération pour la Recherche approfondie ou un import de directives pour Juridique), et un interrupteur de mémoire.

  ![L'onglet Aperçu d'un agent : nom, modèle, description, propriétaire, type d'agent et interrupteur de mémoire.](/docs-images/admin/agents/03-overview-tab.jpg)

- **Connaissances** : activez les [sources de connaissances](/docs/admin/knowledge-sources) que cet agent peut interroger, s'il accepte les téléversements de fichiers des utilisateurs en cours de conversation, et combien de fragments il récupère par requête (top-K).

  ![L'onglet Connaissances, montrant les sources connectées, le top-K de récupération et l'interrupteur d'autorisation de téléversement.](/docs-images/admin/agents/04-knowledge-tab.jpg)

- **Compétences** : attachez des compétences spécifiques à l'agent, ou parcourez une bibliothèque de compétences partagée (« Gérer la bibliothèque ») que tout agent peut utiliser. Gérez cette bibliothèque partagée depuis **[Compétences](/docs/admin/skills)**.

  ![L'onglet Compétences, montrant une compétence spécifique à l'agent et la bibliothèque de compétences partagée.](/docs-images/admin/agents/05-skills-tab.jpg)

**Ce qu'il peut faire**
- **Outils** : un sélecteur avec recherche sur le [catalogue d'outils](/docs/admin/tools) pour ajouter ou retirer ce que cet agent peut appeler.

  ![L'onglet Outils, montrant un outil de requête Snowflake attaché.](/docs-images/admin/agents/06-tools-tab.jpg)

- **Agent à agent** : choisissez si cet agent **répond seul** (gère toute la conversation avec ses propres connaissances, outils et compétences ; le bon choix pour la plupart des spécialistes), **active le routage** (classe l'intention de l'utilisateur et achemine la conversation vers un seul agent spécialiste), ou **active l'orchestration** (agit comme un superviseur, appelant plusieurs agents enfants et combinant leurs résultats). C'est ce qui permet aux utilisateurs finaux de `@mentionner` un autre agent en cours de conversation. Voir le [Guide utilisateur](/docs/user/mentioning-agents).

  ![L'onglet Agent à agent : options « Répond seul » / « Activer le routage » / « Activer l'orchestration ».](/docs-images/admin/agents/07-routing-tab.jpg)

- **Workflow** : attachez un [workflow](/docs/admin/workflows) déjà construit que cet agent doit suivre.

  ![L'onglet Workflow (un agent sans workflow attaché : l'état vide et le bouton « Attacher un workflow »).](/docs-images/admin/agents/08-workflow-tab.jpg)

**Comment les utilisateurs le découvrent**
- **Prompts suggérés** : jusqu'à 6 exemples de prompts de démarrage affichés aux utilisateurs finaux pour cet agent.

  ![L'onglet Prompts suggérés, où vous configurez jusqu'à 6 prompts de démarrage.](/docs-images/admin/agents/09-prompts-tab.jpg)

- **Déploiement** : paramètre de visibilité. Choisissez **Tous** les utilisateurs, **Administrateurs uniquement**, ou **Restreint** à une liste d'autorisation spécifique, avec un sous-ensemble optionnel de testeurs bêta. Un bouton « Envoyer une annonce » notifie les utilisateurs quand vous le rendez disponible.

  ![L'onglet Déploiement : visibilité, utilisateurs autorisés et bouton « Envoyer une annonce ».](/docs-images/admin/agents/10-deploy-tab.jpg)

- **Versions** : voir ci-dessous.

**Comment il se comporte**
- **Évaluation** : jeux de tests, exécutions et planifications pour tester la non-régression des réponses de l'agent. Voir ci-dessous.
- **Retours** : retours soumis par les utilisateurs sur les réponses de cet agent. Voir ci-dessous.

## Évaluation

L'évaluation vérifie si l'agent répond toujours correctement après un changement, une modification du prompt système, une nouvelle source de connaissances, un changement de modèle, en l'exécutant sur un ensemble fixe de paires question/réponse attendue et en notant les résultats. L'onglet contient trois sous-onglets.

### Jeux de tests

Un jeu de tests est un groupe de tests nommé. Cliquez sur **Nouveau jeu de tests**, donnez-lui un nom et une description optionnelle, puis développez-le et cliquez sur **Ajouter un test** pour ajouter des tests individuels. Chaque test est une **question** (ce que vous demanderiez à l'agent) et une **réponse attendue** (à quoi ressemble une réponse correcte). Regroupez les tests par thème ou par le changement qu'ils surveillent, par exemple un jeu pour les questions tarifaires et un autre pour les questions de politique interne.

![Un jeu de tests développé, montrant trois paires question/réponse attendue.](/docs-images/admin/agents/12-evaluation-tests-tab.jpg)

### Exécutions

Une exécution lance tous les tests des jeux de tests choisis contre la configuration actuelle de l'agent, et note chaque réponse sur trois métriques :

| Métrique | Ce qu'elle mesure |
|---|---|
| Exactitude de la réponse | À quel point la réponse réelle correspond à la réponse attendue. |
| Fidélité | Si la réponse est réellement fondée sur les connaissances récupérées par l'agent, et non inventée. |
| Pertinence de la réponse | Si la réponse répond effectivement à la question posée. |

1. Cliquez sur **Lancer une exécution**, nommez-la, et fixez un **seuil** (de 0 à 1) par métrique avec les curseurs. Un test ne réussit que si chaque métrique dépasse son seuil.
2. Choisissez quels jeux de tests exécuter.
3. Cliquez sur **Lancer**. L'exécution apparaît dans le tableau des exécutions avec son statut (en attente, en cours, terminée ou échouée), une étiquette **Brouillon** ou **Publié** indiquant si elle a testé vos modifications non enregistrées ou l'agent en ligne, et un taux de réussite.

   ![Le tableau des exécutions, montrant une exécution terminée avec un taux de réussite de 0/3.](/docs-images/admin/agents/13-evaluation-runs-tab.jpg)

4. Cliquez sur une exécution terminée pour voir les résultats par test : la réponse réelle donnée par l'agent, son score, un badge réussite/échec par métrique, et (pour les réponses basées sur la récupération) les fragments de contexte récupérés. Cliquez sur un contexte pour le lire en entier, ou cliquez sur **Trace** pour ouvrir la trace d'exécution complète de ce test.

   ![La vue détaillée d'une exécution, montrant la réussite/échec par test, les scores par métrique, la réponse réelle et le contexte récupéré.](/docs-images/admin/agents/14-evaluation-run-detail.jpg)

### Planifications

Une planification relance automatiquement les jeux de tests choisis selon une cadence récurrente (toutes les N minutes, heures, jours, semaines, mois ou années), avec ses propres seuils, une date de début et une date de fin optionnelle. Utilisez cela pour détecter les régressions qui ne proviennent pas de modifications de l'agent : une resynchronisation de source de connaissances, un changement de version de modèle en amont, et ainsi de suite. Désactivez une planification avec l'icône d'alimentation sans la supprimer.

![L'onglet Planifications, montrant une planification hebdomadaire.](/docs-images/admin/agents/15-evaluation-schedules-tab.jpg)

### Évaluation et publication

Si l'agent a une exécution d'évaluation terminée pour sa configuration actuelle et que cette exécution a échoué à ses seuils, **Publier** est bloqué et affiche quelles métriques ont échoué. Vous pouvez outrepasser cela avec **Publier quand même**, qui publie malgré l'exécution en échec et enregistre que la publication a eu lieu malgré une évaluation échouée.

### Exemple concret

Tester la gestion par un agent finance d'une question de politique de remboursement, de bout en bout :

1. Dans **Jeux de tests**, créez un jeu nommé `Reimbursement policy`.
2. Ajoutez un test : question `« What is the per-diem for international travel? »`, réponse attendue `« $75 per day for international travel, per the T&E policy. »`.
3. Ajoutez deux ou trois tests supplémentaires couvrant des questions liées (per-diem national, exigences de justificatifs).
4. Dans **Exécutions**, cliquez sur **Lancer une exécution**, nommez-la `Pre-publish check`, laissez les seuils par défaut, sélectionnez le jeu de tests `Reimbursement policy`, et lancez.
5. Une fois terminée, ouvrez-la. Un score de fidélité élevé avec un score d'exactitude faible signifie que l'agent répond bien à partir du vrai document de politique connecté, mais pas ce que vous supposiez qu'il dit. Ouvrez le contexte récupéré pour voir la formulation réelle, puis corrigez la réponse attendue dans le test, pas l'agent. Un score de fidélité faible avec une réponse à l'allure générique signifie au contraire le problème inverse, vérifiez que le bon document est connecté dans l'onglet **Connaissances**.
6. Corrigez le côté qui était en cause, relancez, et une fois que ça réussit, publiez. Si vous passez directement à Publier alors que la dernière exécution échoue encore, vous verrez le blocage et pourrez choisir **Publier quand même** si vous êtes confiant que l'échec n'a pas d'importance pour cette version.
7. Dans **Planifications**, ajoutez une planification hebdomadaire sur le même jeu de tests, pour qu'un futur changement du document de politique ou du prompt de l'agent soit détecté automatiquement au lieu d'attendre la prochaine exécution manuelle.

## Retours

Les utilisateurs finaux peuvent noter n'importe quelle réponse de l'assistant avec un pouce levé ou baissé et un commentaire optionnel, directement dans le chat. Cet onglet est là où ces notes atterrissent pour cet agent.

La ligne de résumé montre le total des retours, le nombre de pouces levés, le nombre de pouces baissés et le taux positif. En dessous, un tableau liste chaque note avec sa date, l'utilisateur et si un commentaire ou une capture d'écran a été joint.

![L'onglet Retours, montrant les statistiques résumées et une note pouce baissé avec un commentaire.](/docs-images/admin/agents/16-feedback-tab.jpg)

Cliquez sur une ligne pour ouvrir le détail complet : le commentaire de l'utilisateur, les messages réels de la conversation autour de cette réponse, les appels d'outils que l'agent a effectués (avec arguments et résultats), les sources de connaissances récupérées, et toute action que la réponse a déclenchée (comme un ticket Jira créé). Un pouce baissé avec un commentaire est généralement le moyen le plus rapide de découvrir ce qui ne va vraiment pas avec un agent, plus rapide que de lire le taux d'erreur du classement dans Analytique.

![Une vue de détail d'un retour : le commentaire de l'utilisateur, l'instantané de la conversation et l'appel d'outil que l'agent a effectué pour répondre.](/docs-images/admin/agents/17-feedback-detail.jpg)

## Brouillon, publication et versions

Les modifications s'enregistrent comme un brouillon. Un point et un indicateur « modifications non enregistrées » apparaissent dans l'en-tête. **Enregistrer** conserve le brouillon sans le rendre actif. **Tester le brouillon** ouvre le chat avec le brouillon non publié pour l'essayer avant que quiconque d'autre ne le voie. **Publier** ouvre un champ de notes et rend le brouillon actif. S'il échoue à un contrôle d'évaluation, une option « Publier quand même » vous est proposée. **Abandonner le brouillon** jette les modifications non enregistrées et revient à la dernière version publiée.

L'onglet **Versions** liste chaque version publiée passée avec son auteur, sa date et ses notes. Cliquez sur **Voir** pour comparer une version à la version actuelle, ou sur **Restaurer** pour y revenir. Restaurer crée une nouvelle version plutôt que de réécrire l'historique.

![L'onglet Versions, montrant l'historique complet de publication avec les actions Voir/Restaurer.](/docs-images/admin/agents/11-versions-tab.jpg)

## Suppression

L'icône de corbeille ouvre une confirmation qui vous avertit si d'autres agents acheminent vers celui-ci via leur onglet Agent à agent. Redirigez-les d'abord si vous ne voulez pas casser leur routage.

## Étape suivante

Une fois publié avec la bonne visibilité, l'agent est prêt pour les utilisateurs finaux. Orientez-les vers le **[Guide utilisateur](/docs/user/getting-started)**.
