# Secrets

Un secret stocke les identifiants dont un **Connecteur** a besoin pour s'authentifier auprès d'un système externe. Vous créez un secret une fois, puis le référencez depuis un ou plusieurs connecteurs. La valeur de l'identifiant elle-même n'est plus jamais réaffichée après l'enregistrement.

![La liste des secrets, montrant le badge de type de chaque secret et le nombre de connecteurs qui l'utilisent.](/docs-images/admin/secrets/01-list.jpg)

## Créer un secret

1. Allez dans **Secrets** dans la barre latérale admin et cliquez sur **Ajouter un secret**.
2. Renseignez :
   - **Slug** et **Nom** : comment vous identifierez ce secret ailleurs.
   - **Type de secret** : `jira`, `s3`, `notion`, `gdrive`, `slack`, `snowflake`, `smtp`, ou `custom`. Cela détermine quels champs d'identifiants apparaissent ensuite.

   ![Le formulaire « Nouveau secret » avec Slug, Nom et Type de secret remplis (S3 sélectionné).](/docs-images/admin/secrets/02-add-form-type.jpg)

3. Renseignez les champs spécifiques au type. Voir le tableau ci-dessous pour savoir où trouver chaque valeur.

   ![Champs d'identifiants spécifiques à S3, remplis avec des valeurs d'exemple.](/docs-images/admin/secrets/03-add-form-s3-fields.jpg)

4. Cliquez sur **Enregistrer le secret**.

## Où trouver chaque identifiant

| Type | Champs | Où le trouver |
|---|---|---|
| Jira | URL de base, Email du compte, Jeton API | L'URL de base est l'adresse de votre site Jira Cloud, par exemple `https://yourcompany.atlassian.net`. Créez le jeton API sur `id.atlassian.com`, sous Paramètres du compte > Sécurité > Jetons API. |
| S3 | ID de clé d'accès, Clé d'accès secrète, Région *(optionnel)*, URL de point de terminaison *(optionnel)* | Créez l'ID de clé d'accès et la clé d'accès secrète dans la console AWS IAM, sous Utilisateurs > Identifiants de sécurité > Créer une clé d'accès. La région est la région AWS de votre bucket, par exemple `us-east-1`. Ne définissez l'URL de point de terminaison que si vous utilisez un stockage compatible S3 autre qu'AWS, comme MinIO. |
| Notion | Jeton d'intégration | Créez une intégration sur `notion.so/my-integrations`, puis copiez le secret d'intégration interne. Notion exige aussi de partager chaque base de données ou page avec cette intégration avant qu'elle puisse la lire. |
| Google Drive | JSON du compte de service, Utilisateur délégué *(optionnel)* | Créez la clé du compte de service dans Google Cloud Console, sous IAM et administration > Comptes de service > Clés > Ajouter une clé > JSON. L'utilisateur délégué n'est nécessaire que pour une délégation à l'échelle du domaine vers les fichiers d'un utilisateur précis. |
| Slack | Jeton du bot, Secret de signature | Les deux proviennent des paramètres de votre application Slack sur `api.slack.com/apps`. Le jeton du bot est sous OAuth & Permissions (il commence par `xoxb-`). Le secret de signature est sur la page Basic Information, sous App Credentials. |
| Snowflake | Identifiant de compte, Utilisateur de service, Clé privée RSA (PEM), Phrase secrète de la clé privée *(optionnel)* | L'identifiant de compte est affiché dans l'interface web Snowflake sous Admin > Accounts, ou fait partie de l'URL de votre compte Snowflake. L'utilisateur de service est un utilisateur Snowflake dédié créé pour cette intégration, pas un compte personnel. La clé privée RSA est générée pour l'authentification par paire de clés et enregistrée pour cet utilisateur dans Snowflake. |
| SMTP Email | Hôte SMTP, Port *(optionnel, 587 par défaut)*, Identifiant *(optionnel)*, Mot de passe *(optionnel)*, Adresse d'expédition, Nom d'expéditeur *(optionnel)* | Le nom d'hôte et les identifiants de votre serveur mail, par exemple `smtp.gmail.com` ou l'hôte de soumission de votre fournisseur. Pour Gmail, l'identifiant est l'adresse complète et le mot de passe doit être un **mot de passe d'application** créé sous Compte Google > Sécurité, pas le mot de passe du compte. Le port `465` utilise SSL, les autres ports passent par STARTTLS. Identifiant et mot de passe ne peuvent rester vides que pour un relais authentifié par IP. |
| Custom | Lignes clé/valeur libres | Cliquez sur **Ajouter un champ** pour chaque paire clé/valeur. Utilisez ceci pour tout système sans type intégré ci-dessus. |

## Modification et réutilisation

Chaque secret de la liste montre combien de connecteurs l'utilisent actuellement. Cliquez sur l'icône crayon pour modifier. Les champs non sensibles (nom, région, etc.) se rechargent dans le formulaire, mais les champs sensibles affichent un placeholder « laisser vide pour conserver » à la place de la vraie valeur, donc vous ne devez ressaisir un identifiant que si vous le faites réellement pivoter.

![Une ligne de secret montrant « utilisé par 1 connecteur », confirmant la réutilisation à travers les connecteurs.](/docs-images/admin/secrets/04-list-used-by.jpg)

## Suppression

L'icône corbeille supprime un secret après une confirmation. Ne supprimez un secret qu'après avoir retiré ou redirigé les connecteurs qui l'utilisent. Vérifiez d'abord le compteur « utilisé par N connecteurs ».

## Étape suivante

Une fois un secret créé, créez un **[Connecteur](/docs/admin/connectors)** correspondant qui l'utilise.
