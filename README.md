# hackathon418

> Working title. The repository will be renamed once the challenge is revealed.

## Mission brief

> Design and implement a functional project powered by AI models.
> The exact problem we will solve is kept secret until the event.

## Team

| Member | GitHub |
| ------ | ------ |
| TBD | [@Maybaah](https://github.com/Maybaah) |
| TBD | [@mvi-kai](https://github.com/mvi-kai) |

## Problem

_To be filled in when the challenge is announced._

## Solution

_What we built, in one paragraph._

## Tech stack

- **Frontend:** React 19 + Vite, plain CSS (`frontend/`).
- **Backend:** one Cloudflare Worker (`backend/`) that serves the built frontend and the `/api/*` routes.
- **Shared:** TypeScript types for every request and response (`shared/`), imported by both sides.
- **AI:** Gemini (`gemini-3.8-flash`, falling back to `gemini-3.5-flash` and `gemini-2.5-flash` when it is overloaded; set in `backend/src/ai/gemini.ts`) through the official `@google/genai` SDK, on the free tier of a Google AI Studio key.
- **Devices:** simulated smart home sensors (`backend/src/devices/simulator.ts`) until real hardware is plugged in.

## Getting started

Needs Node 20+. Run everything from the repository root.

```bash
git clone https://github.com/Maybaah/hackathon418.git
cd hackathon418
npm install
cp backend/.dev.vars.example backend/.dev.vars   # then paste your GEMINI_API_KEY from https://aistudio.google.com/apikey
npm run dev                                      # http://localhost:5173
```

On Windows PowerShell use `npm.cmd` / `npx.cmd` if scripts are blocked, and `copy` instead of `cp`.
If `npm install` reports blocked install scripts, run `npm install-scripts approve esbuild workerd` and `npm rebuild`.

| Command | What it does |
| ------- | ------------ |
| `npm run dev` | Backend on :8787 and frontend on :5173 together; Vite proxies `/api` to the backend |
| `npm run dev:backend` | Only the Worker, for testing routes with curl |
| `npm run dev:frontend` | Only Vite (needs the backend running for `/api`) |
| `npm run check` | TypeScript check of all three packages |
| `npm run build` | Production build of the frontend into `frontend/dist/` |
| `npm run deploy` | Build and deploy to Cloudflare (`npx wrangler login` once) |

Before the first deploy, store the key as a secret: `cd backend && npx wrangler secret put GEMINI_API_KEY`.

## Project structure

```
.
├── shared/src/          API contract: types for every request and response
│   ├── ai.ts            ChatRequest, JsonRequest, Attachment
│   ├── devices.ts       Device, DevicesResponse
│   └── http.ts          HealthResponse, ApiErrorBody
├── backend/
│   ├── src/
│   │   ├── index.ts     route table, static assets
│   │   ├── routes/      one file per route
│   │   ├── ai/          Gemini client, streaming and structured-output helpers
│   │   ├── devices/     simulated sensors
│   │   ├── env.ts       Worker bindings and secrets
│   │   └── http.ts      JSON responses and error mapping
│   └── wrangler.jsonc   Worker config, custom domain
├── frontend/
│   ├── src/
│   │   ├── App.tsx      tabs
│   │   ├── pages/       one file per screen
│   │   ├── components/  reusable UI
│   │   ├── api/         typed fetch client for the backend
│   │   └── lib/         browser helpers (file reading)
│   └── vite.config.ts
└── docs/                notes, architecture, pitch material
```

## Who works where

- Frontend work stays in `frontend/`, backend work in `backend/`.
- `shared/` is the contract between the two. Change it first, in its own small commit, and tell the other person. `npm run check` then shows every place on both sides that needs updating.
- The backend can ship a route with simulated data before the real logic exists, so the frontend is never blocked.

## API

| Route | Body | Returns |
| ----- | ---- | ------- |
| `GET /api/health` | | `HealthResponse` |
| `GET /api/devices` | | `DevicesResponse` |
| `POST /api/chat` | `ChatRequest` | Plain-text stream of the answer |
| `POST /api/json` | `JsonRequest` | JSON that matches `schema` (JSON Schema, `additionalProperties: false` on every object) |

Errors come back as `ApiErrorBody` with a non-2xx status. `files` is a list of attachments built by `readAttachment()` in `frontend/src/lib/files.ts`; they are attached to the last user message.

## Adding a feature

1. Add the request and response types to `shared/src/`.
2. Backend: write the handler in `backend/src/routes/` and register it in the `routes` table in `backend/src/index.ts`. Prompt logic goes in `backend/src/ai/`.
3. Frontend: add a function to `frontend/src/api/client.ts` and build the screen in `frontend/src/pages/`, then add it to `TABS` in `App.tsx`.

For answers the UI has to render, prefer `/api/json` with a schema over parsing free text.

## Demo

Live: https://hackathon.maybaah.com

## Workflow

See [CONTRIBUTING.md](CONTRIBUTING.md).
