# Compétences

Une compétence est une procédure écrite, un ensemble d'instructions au format `skill.md`, qu'un agent peut lire et suivre. Cette page gère la **bibliothèque de compétences partagée** : les compétences que tout agent peut utiliser. Chaque agent a aussi son propre onglet **Compétences** (voir **[Agents](/docs/admin/manage-agents)**) où vous attachez des compétences spécifiques à l'agent ou parcourez cette bibliothèque partagée pour en réutiliser une.

Utilisez une compétence partagée quand plusieurs agents doivent suivre la même procédure. Utilisez une compétence spécifique à un agent quand elle ne s'applique qu'à celui-là.

## Créer une compétence partagée

1. Cliquez sur **Nouvelle compétence**.
2. Renseignez **Nom** et **Description**. La description est ce qu'un agent (et un admin parcourant la bibliothèque) voit avant d'ouvrir le contenu complet, rendez-la donc assez précise pour distinguer les compétences entre elles.
3. Écrivez le **Contenu** au format `skill.md` : un court document d'instructions, typiquement un titre suivi d'étapes numérotées ou à puces.
4. Cliquez sur **Enregistrer la compétence**.

## Consulter, modifier, supprimer

Cliquez sur la carte d'une compétence pour l'ouvrir et lire son contenu complet. De là, **Modifier** rouvre le même formulaire pré-rempli, et **Supprimer** la retire après une confirmation (cela la retire aussi de tout agent qui l'utilise actuellement).

Une compétence peut être **désactivée** sans être supprimée. Une compétence désactivée reste dans la bibliothèque mais les agents cessent de l'utiliser, utile pour retirer temporairement une compétence de la rotation sans perdre son contenu.

## Étape suivante

Attachez une compétence partagée à un agent depuis l'onglet **Compétences** de cet agent dans **[Agents](/docs/admin/manage-agents)**.
