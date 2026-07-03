# Notes RAG Pipeline (LangChain + Make.com)

A self-hosted RAG system over your Obsidian vault (or any folder of markdown
notes). Local embeddings do the retrieval, Claude does the answering, and
Make.com keeps the vector index in sync whenever you edit a note — no
Obsidian plugin required.

```
Obsidian vault ──(Make.com watches folder)──▶ POST /ingest ──▶ Chroma vector store
                                                                       │
                                     you ask a question ──▶ POST /query ──▶ Claude answers
                                                                using retrieved chunks
```

## 1. Local setup

```bash
cd rag-notes-pipeline
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# edit .env: set ANTHROPIC_API_KEY and INGEST_WEBHOOK_SECRET
```

Run it:

```bash
uvicorn app.main:app --reload --port 8000
```

Backfill your existing vault once (replace the path):

```bash
curl -X POST "http://localhost:8000/backfill?vault_path=/path/to/your/obsidian/vault" \
  -H "X-Webhook-Secret: <your INGEST_WEBHOOK_SECRET>"
```

Ask a question:

```bash
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question": "What did I decide about chunking strategy?"}'
```

## 2. Exposing it to Make.com

Make.com's servers need to reach your `/ingest` endpoint over the internet.
Two options:

- **Deploy the FastAPI app** somewhere reachable (Railway, Render, Fly.io, a
  small VPS). Cheapest path for a always-on personal tool.
- **Tunnel your local server** with `ngrok http 8000` while developing —
  gives you a public HTTPS URL that forwards to localhost. Good for testing
  the Make scenario before deploying for real.

Either way, set the resulting base URL aside — you'll paste it into the
Make.com HTTP modules below.

## 3. Make.com scenario blueprint

Since Obsidian has no native cloud webhook, the scenario watches the **cloud
sync folder** your vault already lives in (iCloud Drive, Google Drive, or
Dropbox — whichever you use to sync Obsidian across devices). If you don't
sync your vault yet, Dropbox's free tier is the easiest to wire into Make.

**Scenario name:** `Obsidian Vault → RAG Sync`

| # | Module | Configuration |
|---|--------|----------------|
| 1 | **Dropbox → Watch Files in Folder** (or Google Drive equivalent) | Folder = your vault root. Trigger fires on file create/update. Poll interval: every 15 min (or shortest your plan allows). |
| 2 | **Filter** | Only continue if `File Extension` = `md`. Skip `.obsidian/` config files and attachments. |
| 3 | **Dropbox → Download a File** | Downloads the changed note's raw content as text. |
| 4 | **HTTP → Make a Request** | Method: `POST`. URL: `{your_base_url}/ingest`. Headers: `Content-Type: application/json`, `X-Webhook-Secret: {your secret}`. Body (raw JSON):<br>`{"content": "{{4.data}}", "source_path": "{{2.path_lower}}", "title": "{{2.name}}"}` |
| 5 | **Error handler** on module 4 | Route failures to a Slack/email notification so a bad sync doesn't fail silently. |

**Second scenario for deletions:** `Obsidian Vault → RAG Delete`

| # | Module | Configuration |
|---|--------|----------------|
| 1 | **Dropbox → Watch File/Folder Removals** | Same vault folder. |
| 2 | **Filter** | `.md` files only. |
| 3 | **HTTP → Make a Request** | `POST {base_url}/delete` with `{"source_path": "{{path}}"}` and the same secret header. |

### Notes on this design

- **Upsert by path, not content diffing.** `/ingest` deletes any existing
  chunks for that `source_path` before writing new ones, so editing a note
  and re-syncing never creates duplicate chunks — Make.com doesn't need to
  know anything happened before, just "this file changed."
- **Frontmatter is optional but supported.** If a note starts with `---`
  YAML frontmatter (`title`, `tags`), the pipeline uses it for richer
  metadata and citations.
- **Polling vs. instant.** Dropbox/Google Drive triggers in Make are
  poll-based, so sync isn't instant — expect a few minutes' lag. If you want
  near-instant sync, an Obsidian community plugin (e.g. a local webhook
  trigger on save) posting straight to `/ingest` skips Make.com's polling
  delay entirely, at the cost of the "no plugin" property.

## 4. What's included

```
app/
  config.py        # env-driven settings
  vectorstore.py    # Chroma + local HuggingFace embeddings, cached singletons
  ingest.py         # chunking + upsert-by-path logic
  rag_chain.py       # LangChain LCEL retrieval → Claude answer chain
  main.py           # FastAPI: /ingest /delete /query /backfill /health
vault_sample/        # example note showing the expected frontmatter format
requirements.txt
.env.example
```

## 5. Extending it

- Swap Chroma for a hosted vector DB (Pinecone, Qdrant Cloud) if you want
  the index itself off your machine too — only `vectorstore.py` changes.
- Add a `/query` frontend: this pairs well with a small React chat UI (same
  pattern as your other Claude-API projects) hitting `/query` directly.
- Add re-ranking: pull `k=15` from Chroma, then have Claude (or a cheaper
  step) re-rank down to the 5 most relevant before answering, for larger
  vaults where pure vector similarity gets noisy.
