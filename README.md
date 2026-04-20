# ScrapFather

> "I'm gonna make him a research he can't refuse."

ScrapFather is a Godfather-themed, local-first, agentic deep-research web app.
Give it a topic and a **family of AI agents** - Consigliere, Soldato, and Ghostwriter - that search the web, gather data, and return a fully cited Markdown research report.

Everything runs locally using free and open-source tools.

---

## The Family

| Agent          | Role                                                               | Tools                                                          |
| -------------- | ------------------------------------------------------------------ | -------------------------------------------------------------- |
| Il Consigliere | Plans research, breaks topic into sub-questions and search queries | None (reasoning only)                                          |
| Il Soldato     | Searches web, scrapes content, gathers evidence                    | SearXNG, ddgs, Wikipedia, arXiv, GitHub, Crawl4AI, Trafilatura |
| Il Ghostwriter | Reads evidence and writes final cited report                       | sqlite-vec                                                     |

---

## Tech Stack (100% Open Source)

* **LLM**: Ollama (`llama3.2:3b`, `nomic-embed-text`)
* **Agents**: CrewAI
* **Scraping**: Crawl4AI, Trafilatura, Playwright
* **Search**: SearXNG, ddgs, Wikipedia, arXiv, GitHub APIs
* **MCP**: Fetch MCP, DuckDuckGo MCP
* **Storage**: SQLite + sqlite-vec
* **Backend**: FastAPI + SSE
* **Frontend**: Next.js 15 + Tailwind

---

## Quick Start

### 1. Infrastructure (Docker)

From repo root:

```bash
docker compose up -d
docker exec -it scrapfather-ollama ollama pull llama3.2:3b
docker exec -it scrapfather-ollama ollama pull nomic-embed-text
```

Verify:

```bash
curl http://localhost:11434/api/tags
curl "http://localhost:8888/search?q=test&format=json"
```

---

### 2. Environment Setup

```bash
cp .env.example .env
```

---

### 3. Backend Setup

```bash
cd apps/api
uv sync
uv run playwright install chromium
uv run uvicorn scrapfather.main:app --reload --port 8000
```

Run tests:

```bash
cd apps/api
uv run pytest
```

Run CLI:

```bash
cd apps/api
uv run python -m scrapfather research "history of the espresso machine"
```

---

### 4. Frontend Setup

```bash
cd apps/web
npm install
npm run dev
```

Open: [http://localhost:3000](http://localhost:3000)

---

## Troubleshooting

### ModuleNotFoundError

Use:

```bash
uv run pytest
```

Do NOT run plain `pytest`.

---

### No module named scrapfather

Make sure you are inside:

```bash
cd apps/api
```

---

### pnpm not recognized (Windows)

Use:

```bash
npm install
npm run dev
```

Or install pnpm:

```bash
npm i -g pnpm
```

---

### MCP Fetch not working

Try:

```bash
uvx mcp-server-fetch --help
```

If it fails, disable it:

```
MCP_FETCH_CMD=
```

---

### Crawl4AI fails

Run:

```bash
uv run playwright install chromium
```

---

### SearXNG issues

Some engines may rate-limit.
Fallback to `ddgs` is automatic.

---

## Project Structure

```
.
├── docker-compose.yml
├── infra/searxng/
├── apps/
│   ├── api/
│   └── web/
└── data/
```

---

## Status

MVP (Minimum Viable Product)

* Single topic research
* Single report output
* Fully local execution

Not production ready yet.

---

## Vision

ScrapFather is building toward:

* Fully autonomous research agents
* Multi-source reasoning
* Personal AI research assistant
* Privacy-first local intelligence
