# Utilisateurs et authentification unique

## Inviter des utilisateurs

Allez dans **Utilisateurs** et utilisez la carte d'invitation en haut : saisissez un email et choisissez un rôle, puis cliquez sur **Inviter**.

Les rôles sont :
- **user** : discute avec les agents, aucun accès à la console admin.
- **admin** : accès complet à la console admin.
- **ai_admin** : accès à la console admin centré sur la configuration des agents et de l'IA.
- **analyst** : accès admin limité, arrivant sur Utilisation plutôt que sur Agents (les analystes ne peuvent pas voir la page Agents).

Le tableau des utilisateurs ci-dessous montre l'email de chaque utilisateur, son rôle (modifiable en ligne par ligne, sauf le vôtre), et son statut : **Actif**, **Désactivé**, **Invitation en attente**, ou **Invitation expirée**. Les invitations en attente ont les actions **Renvoyer l'invitation** et **Annuler l'invitation**. Les utilisateurs actifs ont un interrupteur **Désactiver**/**Activer**. Vous ne pouvez pas vous désactiver vous-même.

![La page Utilisateurs : la carte d'invitation en haut et le tableau des membres de l'équipe avec rôles et statuts.](/docs-images/admin/users-and-sso/01-users-list.jpg)

## Authentification unique

Allez dans **Authentification unique** pour configurer un fournisseur d'identité OIDC (OpenID Connect) pour le tenant. Cette plateforme prend en charge une configuration OIDC générique unique, pas plusieurs fournisseurs en parallèle.

Renseignez :
- **Nom du fournisseur** : n'importe quel libellé de votre choix, pour votre propre référence.
- **Client ID** et **Client Secret** : créés lorsque vous enregistrez cette plateforme comme application dans la console admin de votre fournisseur d'identité (Okta, Azure AD, Google Workspace, etc.). Laissez le secret vide en cas de modification pour conserver l'actuel.
- **URL de l'émetteur** : fournie par votre fournisseur d'identité. Elle est spécifique au tenant de votre organisation chez ce fournisseur. Pour Okta, elle ressemble à `https://your-tenant.okta.com`. Pour Azure AD, c'est le point de terminaison OpenID Connect spécifique au tenant affiché sur la page Overview de votre enregistrement d'application. Si vous ne gérez pas vous-même votre fournisseur d'identité, demandez cette valeur à qui le gère.
- Case à cocher **Activé**.

Cliquez sur **Tester la connexion** pour vérifier que le fournisseur répond correctement avant de l'activer réellement. Ce bouton s'active une fois une URL d'émetteur saisie. Puis cliquez sur **Enregistrer**.

![Le formulaire de configuration Authentification unique (Nom du fournisseur, Client ID, URL de l'émetteur, interrupteur Activé).](/docs-images/admin/users-and-sso/02-sso-form.jpg)

## Étape suivante

Une fois le SSO activé, les utilisateurs invités peuvent se connecter via votre fournisseur d'identité au lieu d'un mot de passe. Voir le **[Guide utilisateur](/docs/user/getting-started)** pour ce qu'un utilisateur nouvellement invité voit.
