# persona_chatbot
An AI assistant with user-defined persona.

## Conversation memory

Chat turns are persisted separately from long-term memory. Conversation
summaries are generated after 16 new messages and are combined with recent
messages to provide continuity. The assistant may propose at most one
long-term memory per turn; a proposal is pending and is not used until the
user confirms it. Expired, rejected, superseded, or deleted memories are
never retrieved.

In Chainlit, users can ask **“What do you remember about me?”**, say
**“Forget [saved detail]”**, say **“Change memory [saved detail] to [new
detail]”**, or turn memory on/off. Memory can also be managed through:

- `GET /users/me/memories`
- `GET` and `PUT /users/me/memory-settings`
- `POST /users/me/memories/{memory_id}/decision`
- `PATCH` and `DELETE /users/me/memories/{memory_id}`
- `DELETE /users/me/memories` to delete all memories

Every memory API operation is scoped to the authenticated user. Disabling
memory prevents future extraction and retrieval but preserves saved entries
for review or deletion. Chat history and conversation summaries remain
separate from this setting.

Apply the database schema with `alembic upgrade head`. The application also
creates missing tables on startup for local development.
