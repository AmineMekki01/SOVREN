# Connecteurs

Un connecteur transforme un **[Secret](/docs/admin/secrets)** stocké en une connexion précise et nommée. Par exemple, « notre entrepôt Snowflake de production » ou « l'espace Notion partagé ». D'autres parties de la plateforme (Sources de connaissances, Outils, Paramètres de téléversement) désignent un connecteur par son nom.

![La liste des connecteurs sous forme de grille de cartes, chacune montrant son icône de service, son type et le nom du secret lié.](/docs-images/admin/connectors/01-list.jpg)

## Créer un connecteur

1. Allez dans **Connecteurs** dans la barre latérale admin et cliquez sur **Ajouter un connecteur**.
2. Renseignez Slug et Nom, puis choisissez un **Type de connecteur** : `notion`, `jira`, `s3`, `gdrive`, `slack`, `snowflake`, `smtp`, ou `mcp`.
3. Choisissez un **Secret**. Seuls les secrets correspondant au type de connecteur choisi sont affichés. S'il n'en existe aucun, créez-en un d'abord (voir [Secrets](/docs/admin/secrets)). Les connecteurs MCP réglés sur **Aucune authentification** sautent cette étape.

   ![Le formulaire « Nouveau connecteur » avec Slug, Nom et Type de connecteur réglé sur Snowflake.](/docs-images/admin/connectors/02-add-form.jpg)

4. Certains types nécessitent une configuration supplémentaire. Voici où trouver chaque valeur :
   - **Clé de projet Jira** : affichée dans Jira sous Paramètres du projet > Détails. C'est aussi le préfixe de chaque ticket dans ce projet, par exemple `PROJ` dans `PROJ-123`.
   - **ID d'équipe Slack** : trouvé dans les paramètres de votre espace de travail Slack, ou dans l'URL une fois connecté à Slack dans un navigateur.
   - **Rôle, entrepôt, base de données, schéma Snowflake** : ces éléments existent déjà dans votre compte Snowflake. Trouvez-les dans l'interface web Snowflake sous Admin et Databases. **Schémas autorisés** (obligatoire) et **Tables autorisées** (optionnel) limitent ce qu'un [outil](/docs/admin/tools) `snowflake_query` peut toucher. **Lignes max** et **Délai de requête** sont des limites de sécurité optionnelles.
   - **SMTP Email** : aucun champ supplémentaire ; l'hôte, les identifiants et l'adresse d'expédition sont dans le secret SMTP lié. Utilisez-le sur un [outil Envoyer un e-mail](/docs/admin/tools) pour envoyer depuis votre propre compte mail dans les workflows.
   - **S3** : **Bucket** et **Préfixes autorisés** (optionnels, séparés par des virgules) délimitent ce que les [outils](/docs/admin/tools) `s3_*` peuvent toucher. Une liste ou une clé hors des préfixes autorisés est rejetée avant même l'appel à S3. Laissez les champs vides pour un connecteur utilisé uniquement pour les téléversements dans le chat, dont le bucket vient des paramètres de téléversement.
   - **Serveur MCP** : **URL du point d'accès** d'un serveur MCP distant joignable en HTTPS public sur le port 443 via le transport Streamable HTTP, plus une case **Activé** et un sélecteur **Authentification**. L'URL ne doit contenir ni identifiants, ni requête, ni fragment, et doit résoudre vers une adresse publique. Dans le mode par défaut **Jeton bearer**, le jeton vit dans le secret MCP lié, jamais dans l'URL ni la configuration, et est envoyé dans l'en-tête `Authorization` de chaque requête. Le mode **Aucune authentification** est réservé aux serveurs destinés à être publics : aucun secret n'est lié, aucun identifiant n'est envoyé et l'en-tête Authorization n'est jamais ajouté. Le mode bearer ne bascule jamais silencieusement vers un accès anonyme quand un secret manque ou est invalide. Passer un connecteur de bearer à aucune authentification délie le secret ; l'enregistrement du secret reste dans le coffre. Les serveurs stdio locaux, les points d'accès privés ou internes, les flux OAuth et l'ancien transport SSE ne sont pas pris en charge dans cette première version.

   ![Configuration Snowflake entièrement remplie : secret, rôle, entrepôt, base de données, schéma, schémas/tables autorisés et limites de requête.](/docs-images/admin/connectors/03-snowflake-fields.jpg)

5. Cliquez sur **Enregistrer le connecteur**.

## Tester et modifier

Chaque ligne de connecteur a un bouton de test de connexion (icône de prise). Il interroge l'identifiant en direct et affiche un résultat réussi ou échoué en ligne. Utilisez-le après avoir créé un connecteur, ou chaque fois que vous soupçonnez qu'un identifiant a expiré. L'icône crayon rouvre le même formulaire pour modifier le nom ou la configuration. Le secret et le type sont verrouillés une fois définis ; créez un nouveau connecteur si vous devez pointer vers un autre type de secret.

![Cliquer sur l'icône de test de connexion d'un connecteur existant affiche un résultat « Connecté » en ligne.](/docs-images/admin/connectors/04-test-connection.jpg)

## Serveurs MCP et découverte d'outils

Une carte de connecteur MCP propose une action **Découvrir les outils**. Elle ouvre la liste en lecture seule des outils que le serveur distant annonce actuellement, chacun avec son schéma d'entrée déclaré. Les descriptions distantes et le badge « lecture seule » sont des indications fournies par le serveur, non vérifiées ; traitez-les comme purement informatives. Les outils dont les schémas utilisent des fonctions non prises en charge (références, règles de motif) ou dépassent les limites de taille sont listés mais ne peuvent pas être importés.

Sélectionnez les outils voulus, cochez la confirmation, puis importez. Chaque outil choisi devient une entrée du catalogue liée à ce connecteur, à son nom distant et à une empreinte des schémas déclarés. L'import est l'étape d'autorisation : un outil importé n'appelle rien tant qu'il n'est pas attaché à un agent ou sélectionné dans un nœud Outil d'un workflow. Si le serveur modifie ensuite le schéma d'un outil, les appels échouent proprement et la réimportation signale un conflit au lieu de remplacer silencieusement l'outil. Le schéma examiné est épinglé : si le serveur annonce des schémas différents entre la découverte et l'import, l'import est refusé ; actualisez la découverte et vérifiez la nouvelle liste avant d'importer. Désactiver le connecteur ou supprimer l'outil empêche les nouveaux appels (cela ne rappelle pas une action déjà en cours côté serveur distant).

Pour les connecteurs bearer, restreignez les permissions de l'identifiant côté serveur : un point d'accès public ne garantit pas où vos données sont traitées, et la plateforme ne peut pas limiter ce qu'un outil distant fait des arguments qu'il reçoit. La même prudence s'applique aux serveurs sans authentification, joignables par tout le monde. Il n'y a pas d'étape d'approbation à chaque appel ; vos choix d'import font foi d'autorisation.

## Suppression

La suppression d'un connecteur est bloquée ou déconseillée si autre chose y fait encore référence. La confirmation de suppression liste tout ce qui en dépend, comme une source de connaissances ou la destination S3 des paramètres de téléversement. Redirigez ou supprimez-les d'abord.

## Étape suivante

Utilisez un connecteur pour créer une **[source de connaissances](/docs/admin/knowledge-sources)** pour la récupération, un **[outil](/docs/admin/tools)** pour les requêtes Snowflake, ou définissez-le comme destination dans **[Paramètres de téléversement](/docs/admin/upload-settings)**.
