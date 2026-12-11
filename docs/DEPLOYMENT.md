# Deployment guide

FairHire AI ships as a **single container** that serves the FastAPI API and the compiled React
app from the same origin. That removes CORS from the deployment path and keeps the demo to one
service.

In this image the API is mounted under **`/api`** (for example `/api/jobs`, `/api/auth/login`).
That prefix prevents SPA routes such as `/jobs` and `/evaluation` from colliding with API routes.
`/health` and the FastAPI docs at `/docs` stay unprefixed.

The image needs **at least 2 GB of RAM** because it downloads the `BAAI/bge-small-en-v1.5`
embedding model on first use and loads PyTorch, ChromaDB, and PyMuPDF. The first screening after
a cold start is slower while the model downloads.

## 1. Run locally with Docker

```powershell
# One-time: create the local configuration and choose a provider.
Copy-Item .env.example .env
# For an offline demo leave LLM_PROVIDER=fake.
# For live Gemini set LLM_PROVIDER=google and GEMINI_API_KEY=...

docker compose up --build
# Open http://localhost:8000
# API docs: http://localhost:8000/docs
```

The Compose file mounts the `fairhire-data` volume at `/data`. It holds:

- `app.db` (SQLite)
- `uploads/` (candidate PDFs)
- `chroma/` (vector store)
- `checkpoints.db` (LangGraph)
- `hf-cache/` (embedding model cache)

Keeping that volume is what makes screening runs, audit history, and logins survive a restart.

## 2. Hugging Face Spaces (free demo)

Spaces gives a free Docker host with enough RAM for the embedding model.

1. Create a new Space → **Docker** → blank template.
2. Push this repository to the Space remote (or connect the GitHub repo).
3. In **Settings → Variables and secrets**, add:
   - `AUTH_SECRET` — a long random value
   - `LLM_PROVIDER` — `fake` or `google`
   - `GEMINI_API_KEY` — only when using Google
   - `FRONTEND_BASE_URL` — your public Space URL
   - `CORS_ORIGINS` — your public Space URL (optional when same-origin)
4. Spaces sets `PORT`; the image already honors it.

Spaces storage is ephemeral unless you attach persistent storage. Treat the demo as resettable.

## 3. Render

`render.yaml` is a starting blueprint. The free 512 MB instance is too small for the model, so the
blueprint uses the `starter` plan with a 1 GB disk mounted at `/data`.

1. Push the repository to GitHub.
2. Render → **New → Blueprint** → select the repo.
3. After the first deploy, set `FRONTEND_BASE_URL` to the real `https://<service>.onrender.com`.
4. Add `GEMINI_API_KEY` and set `LLM_PROVIDER=google` if you want live model output; otherwise the
   honest deterministic fallback is used.
5. Add the `SMTP_*` variables only if you want real candidate e-mail delivery.

## 4. Split deployment (Vercel + separate API)

**Vercel can host the React frontend, not this backend as-is.** Vercel Functions are ephemeral and
have no persistent disk, so a deployment there would lose SQLite, uploaded resumes, Chroma vectors
and LangGraph checkpoints on every cold start. The embedding model and PyTorch also exceed practical
serverless bundle and runtime limits. Use Vercel for the static build only, with the API on a host
that has a persistent volume (the Docker image, Render, or a VM).

Use this when the frontend is on Vercel/Netlify and the API is elsewhere.

```powershell
# Frontend build
$env:VITE_API_URL = "https://your-api.example.com"
cd frontend
npm ci
npm run build
```

Then set on the backend:

```dotenv
CORS_ORIGINS=https://your-frontend.example.com
FRONTEND_BASE_URL=https://your-frontend.example.com
```

Do **not** set `FRONTEND_DIST` in this mode, and leave `API_PREFIX` empty so the API stays at its
normal paths. The production frontend build defaults to same-origin requests, so `VITE_API_URL`
is the switch that points it at the separate API.

If you reuse the Docker image as an API-only backend, override `FRONTEND_DIST=` (empty) and
`API_PREFIX=` (empty), and build/serve the frontend separately with `VITE_API_URL` set to the
backend URL.

### Vercel frontend steps

1. Import the repository in Vercel and set **Root Directory** to `frontend`. Vercel auto-detects
   Vite (`npm run build`, output `dist`).
2. Add the environment variable `VITE_API_URL=https://your-api.example.com` for Production (and
   Preview if needed), then redeploy so the value is baked into the build.
3. `frontend/vercel.json` rewrites client-side routes (`/jobs`, `/evaluation`, `/portal/...`) to
   `index.html` so refreshing a deep link does not 404.

## 5. Production checklist

| Item | Action |
|---|---|
| Auth secret | Set a strong random `AUTH_SECRET`; the repo default is demo-only |
| HTTPS | Terminate TLS at the host/reverse proxy; never run the demo auth over plain HTTP |
| CORS | Same-origin container needs nothing; split deployments must list the exact frontend origin |
| Candidate links | Set `FRONTEND_BASE_URL` to the public URL used by candidates |
| Data | Mount `/data` as a persistent disk/volume |
| Model | Set `HF_HOME=/data/hf-cache` so the embedding model is cached with the data |
| LLM | Use `LLM_PROVIDER=google` + `GEMINI_API_KEY`, or `fake` for a clearly labelled offline demo |
| E-mail | Configure Gmail SMTP only if real delivery is intended; otherwise messages remain simulated |
| Uploads | Keep `MAX_UPLOAD_MB` and `MAX_PAGES` conservative for public demos |
| Audit | Only the system administrator can browse the full audit history; keep demo accounts private |
| Health | Point the platform health check at `/health` |

## Known deployment limits

- Demo authentication is e-mail-only with an HMAC token. It is not production authentication.
- SQLite is fine for a demo; a multi-instance deployment needs a shared database and shared
  vector-store/storage layer.
- Chroma runs embedded in the API process; scale out only after moving it to a server.
- Do not store real candidate documents in a public demo. Use the synthetic resumes in
  `sample_data/resumes/`.
