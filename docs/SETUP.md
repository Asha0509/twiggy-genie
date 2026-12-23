# Setup

`setup.sh` has already created the folders, installed the Python packages, added the dataset and made `.env`. These steps need your own accounts.

**Never paste a key or password into a chat, a commit or a screenshot.** Keys go only in `.env` and in Render's environment settings.

## 1. Database: Neon
1. Create a free project at neon.com in AWS Asia Pacific (Singapore), the same region as Render.
2. Create a branch named `test` from the default branch (called `production` in new Neon projects).
3. Under **Connect**, turn off "Connection pooling" and copy each branch's direct string into `.env`: `production` as `DATABASE_URL`, `test` as `TEST_DATABASE_URL`. Paste them as they are; `app/config.py` selects the psycopg 3 driver.

Tests may wipe the test branch, so the two must differ.

## 2. Local model: Ollama
1. Install it from ollama.com.
2. Run `ollama pull qwen3.5:9b` for 16 GB of RAM, or `ollama pull qwen3.5:4b` for 8 GB.
3. Set `LLM_MODEL` in `.env` to the one you pulled.

## 3. Hosted model, for the live link
1. Create a free Gemini API key in Google AI Studio. No payment is needed.
2. Create a free Groq key as the fallback.
3. Save both for step 5. Your laptop keeps using Ollama.

Free tiers may use what you send to improve their products, so test with invented names and addresses.

## 4. GitHub
Create an empty **public** repository named `twiggy-genie`, then:
```bash
git add .
git commit -m "Project docs and setup"
git remote add origin https://github.com/YOUR_USERNAME/twiggy-genie.git
git push -u origin main
```

## 5. Deploy: Render (once `/healthz` exists)
1. New web service from the repo, free plan.
2. Build command: `pip install uv && uv sync --frozen --no-dev`
3. Start command: `uv run --no-dev uvicorn app.main:app --host 0.0.0.0 --port $PORT`
4. Environment variables:

| Name | Value |
|---|---|
| `DATABASE_URL` | Neon main connection string |
| `PUBLIC_BASE_URL` | Your Render address |
| `LLM_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai/` |
| `LLM_MODEL` | `gemini-3.5-flash-lite` |
| `LLM_API_KEY` | Gemini key |
| `LLM_FALLBACK_BASE_URL` | `https://api.groq.com/openai/v1` |
| `LLM_FALLBACK_MODEL` | `openai/gpt-oss-120b` |
| `LLM_FALLBACK_API_KEY` | Groq key |

5. Add a free uptime monitor that opens `/healthz` every 10 minutes. Keep it on until 31 Jan.

## 6. Start building
Run `claude` in the project folder and paste:

> Read CLAUDE.md and every file in docs/. Tell me in 10 lines what we are building, and list any contradiction or gap you find. Then plan Phase 0 only: the files you will create and why. Wait for my OK before writing code.

Start each later phase the same way, in a fresh session.
