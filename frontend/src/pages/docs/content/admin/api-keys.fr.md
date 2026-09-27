# Clés API d'agents

Une clé API d'agent permet à un système externe d'appeler l'un de vos agents publiés directement, sans passer par l'interface de chat. Utilisez-la pour exposer un agent à un bot Slack, un pipeline CI, un outil interne, ou un client LLM compatible MCP comme Claude Desktop ou Cursor.

Chaque clé est limitée à un seul agent. Une clé pour l'agent RH ne peut pas invoquer l'agent Finance. Les clés appartiennent uniquement à votre tenant ; aucun autre tenant ne peut les voir ni les utiliser.

![La liste des clés API d'agents, affichant le nom de chaque clé, l'agent, la date de dernière utilisation, et les actions de révocation/suppression.](/docs-images/admin/api-keys/01-list.jpg)

## Créer une clé

1. Allez dans **Clés API** dans la barre latérale d'administration (sous **Intégrations**) et cliquez sur **Ajouter une clé**.
2. Choisissez un agent **publié** dans la liste déroulante. Seuls les agents publiés apparaissent ; si celui que vous voulez manque, publiez-le d'abord depuis **[Agents](/docs/admin/manage-agents)**.
3. Donnez à la clé une **étiquette** qui décrit où elle sera utilisée, par exemple `Bot Slack` ou `Pipeline CI`.
4. Cliquez sur **Créer la clé**.

La clé est affichée **une seule fois**, préfixée par `sovren_sk_`. Copiez-la immédiatement. Vous ne pourrez plus la revoir ; seul un hash est stocké.

![La bannière de clé avec la clé en clair et un bouton de copie.](/docs-images/admin/api-keys/02-key-created.jpg)

## Utiliser la clé

Envoyez la clé comme token Bearer dans l'en-tête `Authorization`. Trois endpoints l'acceptent :

| Méthode | Endpoint | Objectif |
|---|---|---|
| `GET` | `/api/gateway/agents` | Lister l'agent que cette clé peut invoquer |
| `POST` | `/api/gateway/agents/{slug}/invoke` | Invoquer l'agent, obtenir la réponse complète |
| `POST` | `/api/gateway/agents/{slug}/stream` | Invoquer l'agent, diffuser la réponse via SSE |

### Invocation non-streaming

```bash
curl -X POST https://votre-platforme.example.com/api/gateway/agents/hr_specialist-1/invoke \
  -H "Authorization: Bearer sovren_sk_..." \
  -H "Content-Type: application/json" \
  -d '{"message":"Quelle est la politique de télétravail ?"}'
```

Réponse :

```json
{
  "conversation_id": "abc-123",
  "message_id": "def-456",
  "content": "La politique de télétravail autorise...\n\n**Sources:**\n1. [Politique de télétravail.pdf](https://...)",
  "agent": "hr_specialist-1",
  "sources": [
    { "rank": 1, "title": "Politique de télétravail.pdf", "url": "https://s3.../brut", "id": "...", "download_url": "/api/knowledge/documents/.../download" }
  ]
}
```

Chaque source porte deux liens : `url` est l'adresse brute de l'objet (souvent un chemin S3 privé qui ne s'ouvre pas dans un navigateur), et `download_url` se résout en un lien présigné à courte durée qui ouvre ou télécharge réellement le fichier. Appelez-le avec la même clé Bearer ; il renvoie `{ "url": "...", "filename": "...", "content_type": "..." }` (ou `?redirect=1` pour un 307 direct vers le fichier).

### Invocation streaming (SSE)

```bash
curl -N -X POST https://votre-platforme.example.com/api/gateway/agents/hr_specialist-1/stream \
  -H "Authorization: Bearer sovren_sk_..." \
  -H "Content-Type: application/json" \
  -d '{"message":"Quelle est la politique de télétravail ?"}'
```

La réponse est un flux SSE d'événements `token` (chacun portant un delta de texte), d'événements `sources` optionnels, et d'un événement final `done`.

## Conversations multi-tours

Les endpoints invoke et stream acceptent un `conversation_id` optionnel dans le corps de la requête.

- **Omettez-le** pour démarrer une nouvelle conversation. La réponse inclut un `conversation_id` que vous pouvez réutiliser.
- **Incluez-le** pour continuer dans la même conversation. L'agent voit tout l'historique des messages précédents, comme un utilisateur le ferait dans l'interface de chat.

```bash
# Tour 1 — démarrer une nouvelle conversation
curl -X POST .../invoke \
  -H "Authorization: Bearer sovren_sk_..." \
  -d '{"message":"Bonjour, je m'appelle Amine"}'
# → {"conversation_id": "abc-123", "content": "Bonjour Amine !", ...}

# Tour 2 — continuer la même conversation
curl -X POST .../invoke \
  -H "Authorization: Bearer sovren_sk_..." \
  -d '{"conversation_id": "abc-123", "message": "Comment je m'appelle ?"}'
# → {"conversation_id": "abc-123", "content": "Vous vous appelez Amine.", ...}
```

La mémoire à long terme de l'agent est **désactivée** pour les appels par clé API : l'agent ne récupère ni ne stocke de souvenirs entre des conversations distinctes. L'historique de conversation au sein d'un même `conversation_id` fonctionne normalement.

## MCP (Model Context Protocol)

La même clé expose également l'agent comme un outil MCP, afin qu'un client compatible MCP comme Claude Desktop ou Cursor puisse l'appeler directement.

Ajoutez ceci à la configuration de votre client MCP :

```json
{
  "mcpServers": {
    "sovren-rh": {
      "url": "https://votre-platforme.example.com/api/gateway/mcp"
    }
  }
}
```

Configurez le client pour envoyer cet en-tête avec chaque requête MCP :

```text
Authorization: Bearer sovren_sk_...
```

Les clés sont acceptées uniquement dans l'en-tête `Authorization`. Ne placez jamais une clé dans une URL : les clés dans la chaîne de requête sont rejetées, car les URL peuvent être conservées dans l'historique du navigateur, les journaux de proxy, la supervision et les captures de support.

Le serveur MCP implémente `initialize`, `ping`, `tools/list`, et `tools/call`. Chaque clé expose exactement un outil, son agent associé, avec un seul argument `message` de type chaîne.

## Révocation et suppression

- **Révoquer** (icône d'interdiction) arrête immédiatement le fonctionnement de la clé. La clé reste dans la liste avec un badge « Révoquée » pour conserver une trace d'audit. C'est le bon choix si la clé a pu fuiter.
- **Supprimer** (icône de corbeille) retire définitivement la clé. N'utilisez ceci que lorsque vous êtes sûr de ne plus avoir besoin d'aucune trace de la clé.

Une clé révoquée ne peut pas être réactivée. Si vous avez besoin d'une clé fonctionnelle à nouveau, créez-en une nouvelle.

## Notes de sécurité

- La clé en clair n'est affichée qu'à la création. Seul un hash SHA-256 est stocké.
- Une clé est limitée à un agent et un tenant. Elle ne peut pas invoquer d'autres agents ni accéder à d'autres tenants.
- La révocation prend effet immédiatement ; la prochaine requête avec cette clé est rejetée.
- Les clés ne nécessitent pas de JWT utilisateur. La clé elle-même est le credential, elle fonctionne donc depuis des machines et des services sans session navigateur.
- Traitez les clés comme des mots de passe. Stockez-les dans un gestionnaire de secrets, pas dans le contrôle de code source.
