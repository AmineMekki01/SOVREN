# Compétences

## Ensembles de fichiers et révisions

Le bouton **Importer un ensemble de compétences** accepte un fichier `SKILL.md`
ou un ZIP contenant ce fichier à la racine et des ressources texte. Le fichier
commence par des métadonnées YAML :

```markdown
---
name: repository-checks
description: Appliquer les vérifications existantes du dépôt.
---
Lire references/checklist.md avec read_skill, puis suivre les instructions du projet.
```

Vérifiez le contenu, la liste des ressources et la provenance avant publication.
Un ensemble accepte jusqu’à 64 fichiers, 64 Ko par fichier et 256 Ko de texte au
total ; le ZIP est limité à 512 Ko. Les chemins doivent être relatifs. Les liens,
les entrées chiffrées et les chemins en double sont refusés.

L’agent voit d’abord les noms, descriptions et révisions. Il lit le corps avec
`read_skill`, puis une ressource avec `resource_path`. Les fichiers restent dans
la bibliothèque et sont fournis comme texte ; ils ne sont pas copiés dans le
dépôt ni exécutés automatiquement. Les autorisations existantes restent applicables.

L’historique conserve les révisions et leurs ressources. Une restauration crée
une nouvelle révision sans effacer les précédentes, dans la limite de 100 révisions.
Les agents gardent leur révision affectée lorsque la bibliothèque évolue. Modifiez
la sélection dans **Agents → Compétences**, puis publiez le brouillon de l’agent
si nécessaire. Désactiver une compétence révoque aussi ses anciennes révisions.

Les **Extensions** permettent d’affecter des versions approuvées par l’équipe
Sovren à des outils et connexions MCP existants. Vérifiez la version et les outils
avant confirmation. Les agents publiés reçoivent un brouillon. L’équipe Sovren gère
les versions dans **Plateforme → Extensions**. Un manifeste publié est immuable ;
sa révocation interrompt les exécutions concernées. Les identifiants restent dans
les connecteurs et secrets du client. Aucun plugin npm ou OpenCode exécutable
n’est installé dans le serveur partagé.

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
