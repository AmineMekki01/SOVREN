# Journal d'audit

Un registre des actions administratives sensibles sur votre tenant : qui a fait quoi, et quand. Utilisez-le pour répondre à « qui a fait pivoter ce secret » ou « qui a publié cet agent » après coup.

## Ce qui est enregistré

Des actions comme créer, faire pivoter ou supprimer un [secret](/docs/admin/secrets), créer ou supprimer un [connecteur](/docs/admin/connectors), et publier un [agent](/docs/admin/manage-agents). Chaque entrée enregistre l'email de l'auteur, l'action (un code fixe comme `secret.rotate` ou `agent.publish`), le type et l'ID de la cible, et un horodatage.

## Filtrage

Affinez la liste par **Auteur** (choisissez un utilisateur dans la liste déroulante) ou par **Action** (les puces de filtre rapide en dessous). Combinez les deux pour répondre à quelque chose de précis, par exemple « cet admin a-t-il déjà fait pivoter un secret ».

## Étape suivante

Pour une vue en direct de ce qui fonctionne actuellement, plutôt qu'un historique de qui a changé quoi, voir **[État du système](/docs/admin/system-status)**.
