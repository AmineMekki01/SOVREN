# État du système

Une vue en direct de si les intégrations de votre tenant fonctionnent réellement, pas seulement configurées. Utilisez ceci quand quelque chose semble cassé et que vous devez savoir s'il s'agit d'un problème de synchronisation, d'un problème de connecteur, ou d'autre chose.

## Bannière générale

Une bannière unique verte ou ambre en haut : tout est opérationnel, ou quelque chose est dégradé. Elle indique depuis combien de temps la page a été actualisée pour la dernière fois.

## Sources de connaissances

Un tableau de chaque [source de connaissances](/docs/admin/knowledge-sources) avec son statut de synchronisation (Prêt, En cours, En attente, ou Erreur), son nombre de fragments, le connecteur qu'elle utilise, et depuis combien de temps elle a été synchronisée pour la dernière fois. Une source bloquée sur Erreur ou En attente depuis longtemps est le premier endroit à vérifier quand un agent semble manquer de contenu qu'il devrait avoir.

## Connecteurs

Une grille de chaque [connecteur](/docs/admin/connectors) configuré avec son type et son slug, confirmant qu'il est enregistré et joignable.

## Actualisation automatique

Le bouton **En direct** active ou désactive l'actualisation automatique toutes les 5 minutes. Cliquez sur **Actualiser** pour vérifier immédiatement plutôt que d'attendre.

## Étape suivante

Si une source de connaissances affiche Erreur ici, ouvrez **[Sources de connaissances](/docs/admin/knowledge-sources)** pour une resynchronisation manuelle.
