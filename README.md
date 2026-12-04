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

- **Frontend:** React 19 + Vite, plain CSS (`src/`).
- **Backend:** one Cloudflare Worker (`worker/`) that serves the built frontend and the `/api/*` routes.
- **AI:** Gemini (`gemini-3.8-flash`, falling back to `gemini-3.5-flash` and `gemini-2.5-flash` when it is overloaded; set in `worker/gemini.ts`) through the official `@google/genai` SDK, on the free tier of a Google AI Studio key.
- **Files:** images and PDFs go to Gemini as-is; `.xlsx`/`.csv`/`.txt` are turned into text in the browser.

## Getting started

Needs Node 20+.

```bash
git clone https://github.com/Maybaah/hackathon418.git
cd hackathon418
npm install
cp .dev.vars.example .dev.vars   # then paste your GEMINI_API_KEY from https://aistudio.google.com/apikey
npm run dev                      # http://localhost:5173
```

If `npm install` reports blocked install scripts, run `npm install-scripts approve esbuild workerd` and `npm rebuild`.

| Command | What it does |
| ------- | ------------ |
| `npm run dev` | Frontend and Worker together, with hot reload |
| `npm run check` | TypeScript check |
| `npm run build` | Production build into `dist/` |
| `npm run deploy` | Build and deploy to Cloudflare (`wrangler login` once) |

Before the first deploy, store the key as a secret: `npx wrangler secret put GEMINI_API_KEY`.

## API

| Route | Body | Returns |
| ----- | ---- | ------- |
| `GET /api/health` | | `{ ok, model, key }` |
| `POST /api/chat` | `{ system?, messages: [{role, content}], files? }` | Plain-text stream of the answer |
| `POST /api/json` | `{ system?, prompt, schema, files? }` | JSON that matches `schema` (JSON Schema, `additionalProperties: false` on every object) |

`files` is a list of attachments built by `readAttachment()` in `src/files.ts`; they are attached to the last user message.

## Project structure

```
.
├── worker/
│   ├── index.ts     routes: /api/health, /api/chat, /api/json, static assets
│   └── gemini.ts    model id, client, streaming and structured-output helpers
├── src/
│   ├── App.tsx      Chat and Structured JSON demo tabs
│   ├── api.ts       fetch helpers for the routes above
│   ├── files.ts     turns a picked File into an attachment
│   └── styles.css
├── docs/            notes, architecture, pitch material
├── wrangler.jsonc   Worker config
└── vite.config.ts
```

## Adding a feature

1. Put the prompt logic in `worker/gemini.ts` (or a new file next to it).
2. Add a route in `worker/index.ts`.
3. Call it from `src/api.ts` and build the screen in `src/`.

For answers the UI has to render, prefer `/api/json` with a schema over parsing free text.

## Demo

Live: https://hackathon.maybaah.com

## Workflow

See [CONTRIBUTING.md](CONTRIBUTING.md).
