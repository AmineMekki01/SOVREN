# Paramètres de téléversement

Cette page contrôle si les utilisateurs finaux peuvent joindre des fichiers à un message de chat, et où ces fichiers sont stockés. C'est un paramètre global par tenant, pas par agent, même si un agent peut individuellement désactiver les téléversements pour lui-même dans son propre onglet Connaissances. Voir [Agents](/docs/admin/manage-agents).

## Prérequis

Les téléversements ont besoin d'une destination. Avant de configurer cette page, créez un [Secret](/docs/admin/secrets) de type S3 et un [Connecteur](/docs/admin/connectors) S3 correspondant.

## Configuration

1. Allez dans **Paramètres de téléversement**.
2. Activez **Activer les téléversements**.
3. Sous **Destination S3**, choisissez le connecteur S3 à utiliser. Seuls les connecteurs de type S3 sont listés ; un avertissement s'affiche s'il n'en existe encore aucun. Définissez un nom de Bucket et un Préfixe de base.
4. Sous **Politique**, définissez :
   - **Jours de rétention** (0 à 365 ; 0 signifie conserver les fichiers téléversés indéfiniment)
   - **Taille de fichier max en Mo** (1 à 500)
   - **Chiffrement** : `SSE-S3 (AES256)` ou `SSE-KMS`
5. Cliquez sur **Enregistrer les paramètres**.

![Le formulaire complet des Paramètres de téléversement : interrupteur d'activation, Destination S3, et champs de Politique.](/docs-images/admin/upload-settings/01-settings-form.jpg)

## Étape suivante

Une fois activé, les utilisateurs finaux voient une icône de trombone dans le compositeur de message. Voir **[Téléverser des fichiers](/docs/user/uploading-files)** dans le Guide utilisateur. Les téléversements n'apparaissent que pour les agents dont l'onglet Connaissances propre n'a pas désactivé cette fonction.
