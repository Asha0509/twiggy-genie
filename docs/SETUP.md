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
1. Create a free key at build.nvidia.com (developer account, no payment): open a model page, then Get API Key. It starts with `nvapi-`.
2. Create a free key at console.groq.com (Groq, not xAI's Grok) for the fallbacks.
3. Save both for step 5 and put them in `.env` too (or use Ollama locally).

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
Use a Render account with no other free web services: free services in one workspace share 750 hours a month, and keeping this one awake takes 744 in January.

1. In Render: **New → Blueprint**, connect GitHub and pick this repo. `render.yaml` sets the free plan, Singapore, the build and start commands and the `/healthz` check.
2. Paste the Neon `production` string when asked for `DATABASE_URL`.
3. Add the rest under the service's **Environment** tab when their phase starts (Render asks only on first creation):

| Name | Value |
|---|---|
| `DATABASE_URL` | Neon `production` connection string (asked by the Blueprint) |
| `PUBLIC_BASE_URL` | Your Render address |
| `LLM_BASE_URL` | `https://integrate.api.nvidia.com/v1` |
| `LLM_MODEL` | `qwen/qwen4-35b-a3b,nvidia/nemotron-3.5-lightning-30b-a3b` |
| `LLM_API_KEY` | NVIDIA key |
| `LLM_FALLBACK_BASE_URL` | `https://api.groq.com/openai/v1` |
| `LLM_FALLBACK_MODEL` | `qwen/qwen3.8-27b,openai/gpt-oss-20b` |
| `LLM_FALLBACK_API_KEY` | Groq key |

4. Add a free uptime monitor that opens `/healthz` every 10 minutes. Keep it on until 31 Jan.

## 6. Start building
Run `claude` in the project folder and paste:

> Read CLAUDE.md and every file in docs/. Tell me in 10 lines what we are building, and list any contradiction or gap you find. Then plan Phase 0 only: the files you will create and why. Wait for my OK before writing code.

Start each later phase the same way, in a fresh session.
