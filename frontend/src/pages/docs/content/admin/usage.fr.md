# Utilisation

Chaque réponse d'agent coûte des **crédits**, une unité normalisée qui tient compte des différences de coût entre modèles et tokens pour pouvoir comparer l'utilisation entre modèles sur une seule échelle. Cette page suit combien de crédits votre tenant a utilisés, sur quoi, et par qui.

## Statut des crédits

La bannière en haut montre toujours **crédits utilisés / crédits inclus** pour la période actuelle, avec une barre de progression. La barre et la couleur du panneau changent selon l'urgence : couleur normale en dessous de votre seuil d'alerte, couleur d'avertissement une fois franchi, et couleur de danger une fois à 100 %. Elle indique aussi si le **dépassement** est activé, c'est-à-dire si le tenant peut continuer à utiliser l'application au-delà de ses crédits inclus (généralement facturé en supplément) ou est bloqué jusqu'à la prochaine période.

## Graphique d'utilisation quotidienne

Un graphique en barres des crédits consommés par jour, sur une période que vous choisissez : 7, 14, 30 ou 90 jours. Survolez une barre pour voir la date exacte et le nombre de crédits.

## Répartition

Sous le graphique, des onglets répartissent l'utilisation totale par **Agent**, **Utilisateur**, ou **Modèle**, chacun sous forme de tableau triable de noms et de totaux en crédits. C'est le moyen le plus rapide de répondre à « qu'est-ce qui pilote réellement notre utilisation ».

## Paramètres du forfait

Les admins et les admins IA voient un quatrième onglet, **Paramètres du forfait**, pour configurer :

- **Crédits mensuels** : combien de crédits le tenant reçoit par période.
- **Seuil d'alerte** : le pourcentage des crédits mensuels qui déclenche la couleur d'avertissement sur la bannière de statut.
- **Dépassement** : un interrupteur pour autoriser ou non l'utilisation à continuer au-delà des crédits mensuels.

## Requêtes récentes

Un tableau paginé des requêtes individuelles : horodatage, utilisateur, agent, modèle, nombre d'appels, et crédits. Filtrez par agent, utilisateur ou modèle avec les listes déroulantes au-dessus du tableau, utile pour retracer un pic inattendu jusqu'à une requête précise.

## Cache de prompt

Lorsqu'un fournisseur de modèle prend en charge le cache de prompt, la plateforme réutilise la partie stable d'une requête (instructions de l'agent, schémas d'outils et contenu antérieur de la conversation) et signale les tokens d'entrée réutilisés comme **lectures du cache**. La version réservée au personnel affiche le résumé de la période : lectures et écritures du cache, part d'entrée mise en cache, et nombre d'appels ayant fourni des données de cache.

Inconnu ne signifie pas zéro. Les anciens appels et les fournisseurs qui ne signalent pas les détails du cache apparaissent comme inconnus, et non comme une absence de réutilisation. La part de cache concerne les tokens d'entrée, pas le pourcentage économisé sur la facture totale : la sortie, les écritures du cache, l'entrée non mise en cache, les nouvelles tentatives et la marge restent facturés.

Pour une conversation de codage, ouvrez **Coût de la session et cache de prompt** dans le panneau de l'espace de travail pour voir les totaux par modèle et les appels récents.

## Étape suivante

Pour des métriques de qualité par agent plutôt que le coût, voir **[Analytique](/docs/admin/analytics)**.
