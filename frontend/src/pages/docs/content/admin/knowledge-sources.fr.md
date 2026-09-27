# Sources de connaissances

Une source de connaissances est un contenu précis : une base de données ou une page Notion, un bucket S3, ou un dossier Google Drive. Elle est synchronisée et rendue interrogeable pour qu'un agent puisse y puiser. Les sources de connaissances sont attachées à des agents individuels depuis l'onglet **Connaissances** de l'agent. Cette page sert à les créer et les gérer.

![La liste des sources de connaissances, montrant le badge de type, le statut, le nombre de fragments, le connecteur et le chemin S3 de chaque source.](/docs-images/admin/knowledge-sources/01-list.jpg)

## Créer une source

1. Allez dans **Sources de connaissances** et cliquez sur **Ajouter une source**.
2. Renseignez Slug et Nom, puis choisissez le **Type de source** : Notion, Bucket S3, ou Google Drive.
3. Choisissez un **Connecteur** du type correspondant. Créez-en un d'abord dans [Connecteurs](/docs/admin/connectors) s'il n'en existe aucun.

   ![La fenêtre « Nouvelle source de connaissances » avec le Type de source réglé sur Bucket S3 et un connecteur sélectionné.](/docs-images/admin/knowledge-sources/02-add-modal.jpg)

4. Pointez vers le contenu réel :
   - **Notion** : basculez entre parcourir les Bases de données ou les Pages, cliquez sur Parcourir, et choisissez-en une dans les résultats, ou collez directement un ID de base de données ou de page.
   - **S3** : cliquez sur « Lister les buckets » et choisissez-en un, ou saisissez un nom de bucket manuellement, plus un préfixe de dossier optionnel pour limiter la synchronisation à un sous-dossier.
   - **Google Drive** : cliquez sur « Parcourir Drive » et naviguez dans les dossiers avec le fil d'Ariane en haut, puis cliquez sur « Utiliser ce dossier », ou choisissez un dossier précis dans la liste, ou collez un ID de dossier manuellement.

   Le mode de parcours suit le même schéma pour les trois types. L'image ci-dessous montre le flux S3 après avoir cliqué sur « Lister les buckets » :

   ![Après avoir cliqué sur « Lister les buckets », le menu déroulant de bucket et les champs de saisie manuelle qui apparaissent.](/docs-images/admin/knowledge-sources/03-bucket-list.jpg)

5. Cliquez sur **Créer la source**.

## Synchronisation

Une nouvelle source démarre avec le statut **en attente**. Cliquez sur **Synchroniser** sur sa ligne pour importer le contenu. Le bouton tourne pendant la synchronisation, et le badge de statut passe à **en cours**, puis **prêt** (ou **erreur** ou **partiel** si certains documents ont échoué). Cliquez sur **Détails** sur n'importe quelle source pour voir le nombre de fragments par document et les dates de dernière modification, et pour revérifier le statut sans réimporter.

![La fenêtre de statut de synchronisation d'une source existante, montrant le nombre de documents, le nombre de fragments et le tableau par document.](/docs-images/admin/knowledge-sources/04-sync-details.jpg)

Relancer Synchroniser à tout moment récupère le contenu nouveau ou modifié depuis la dernière synchronisation.

## Recherche et filtrage

Utilisez la barre de recherche au-dessus de la liste pour filtrer par nom, slug ou nom de connecteur, et les listes déroulantes de type ou de statut pour affiner la liste. Utile dès que vous avez plus d'une poignée de sources.

![La barre de recherche filtrant la liste jusqu'à une seule source correspondante.](/docs-images/admin/knowledge-sources/05-search-filter.jpg)

## Renommer et supprimer

L'icône crayon renomme une source sur place. L'icône corbeille ouvre une confirmation avant suppression. Supprimer une source retire ses documents importés et ses fragments de la récupération, donc tout agent qui l'utilise perd immédiatement l'accès à ce contenu.

## Étape suivante

Attachez la source à un agent depuis l'onglet **Connaissances** de cet agent. Voir **[Agents](/docs/admin/manage-agents)**.
