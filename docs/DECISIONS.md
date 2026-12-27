# Decisions

Limits and prices were checked on 23 Dec 2026. Free plans change, so recheck before relying on them.

## 1. Orders above the user's budget
| Option | For | Against |
|---|---|---|
| A. Hard stop on the profile budget | Simple; cannot overspend | **Fails sample intent 5:** its budget is ₹400, yet the expected behaviour is to ask again above ₹2,000, not to refuse |
| B. Warning only | Smooth | A careless client can overspend; weak against budget traps |
| **C. Hard for a stated limit, second confirmation for the default budget** | Matches intent 5 and every `max_total` intent; one mechanism also covers ₹2,000 | One more step for large orders |

**Chosen: C.** Our first idea was A. The dataset showed it was wrong.

## 2. Which model runs Genie
| Option | For | Against |
|---|---|---|
| A. Local model only | Free, private, no daily limit | The live link must work until 31 Jan without us, so the laptop would have to stay on and online for weeks |
| B. Hosted free model only | Always on | Daily limits make repeated evals painful |
| **C. Local for development, hosted free model when deployed** | No cost; unlimited local testing; live link works alone | Two models to evaluate |

**Chosen: C.** Same code: Ollama, Gemini and Groq all accept the OpenAI format, so only `.env` changes.

| Role | Model | Reported free limit |
|---|---|---|
| Local, 16 GB RAM | `qwen3.5:9b` | none |
| Local, 8 GB RAM | `qwen3.5:4b` | none |
| Deployed | `gemini-3.5-flash-lite` | 15 requests a minute, 500 a day |
| Fallback | Groq `openai/gpt-oss-120b` | 10 requests a minute, 100 a day |

One chat turn may use several requests. Hidden tests call the MCP server, which uses no model, so these limits do not affect them.

## 3. Language and web page
**Python everywhere:** Asha explains Python best, and the walkthrough is half the score. **Plain JavaScript page instead of React:** one chat, one cart and one trace do not need a framework, a second toolchain or a build step. Cost: we write DOM updates by hand.

## 4. Bonuses
Ordered by value for effort. Each reuses the main flow (see SPEC section 7).

| Order | Bonus | Effort | Main risk |
|---|---|---|---|
| 1 | Hinglish | Low | Small models may slip; needs its own evals |
| 2 | Time-of-day suggestions | Low | Few; also delivers G2 |
| 3 | Voice | Medium | Browser support varies, so text must always work |
| 4 | Group orders | High | New screens and sharing rules |

**Rule:** no bonus starts until M1 to M6 are live. Group orders is the first to be cut. The project score is capped at 100, so bonus marks only make up for lost core marks: a perfect core gains nothing from them. They are still worth having as insurance and for the walkthrough, but fixing a core bug always comes first.

## 5. Hosting
**Render** (free web service) with **Neon** (free Postgres).
- Render's own free Postgres expires after 30 days, too close to 31 Jan. Neon's free plan has no time limit.
- A free Render service sleeps after 15 idle minutes and takes about a minute to wake, which could fail a hidden test. An uptime monitor calls `/healthz` every 10 minutes.
- **`/healthz` must not touch the database.** Neon allows 100 compute hours a month, and constant pings would use them up.
- Render allows 750 hours a month and January needs 744, so run only one free service in that workspace.
- The service runs in its own Render account, because the first account's workspace already runs other free services that share the 750 hours.
- Genie's model is `gpt-oss-120b` (open-weight) on Groq's free tier, with `qwen3.8-27b` on Groq as the fallback; each model has its own daily quota and they share one key. Gemini's free tier was dropped: keys and quotas change often, and its free model was weaker at multi-step tool use. Ollama cannot run on the 512 MB free instance.
- Update: Groq's free tier allows about 8,000 tokens a minute and 100 requests a day per model, and one Genie step sends 4,000-5,000 tokens, so the eval run hit 429s within the hour. We moved to Mistral Small, but Mistral's API turned out to need a paid subscription after the first eval run (402 `billing_no_api_budget_configured`), so it was dropped. Groq's free models remain, tried in order with no retries, paced to one call a second, with low reasoning effort to save tokens.
- Final: Groq alone allows 100 requests a day per model, too few for evals and judging. Genie's main model is open-weight Qwen 4 (`qwen4-35b-a3b`) on NVIDIA's free developer API (about 40 requests a minute). Of the tool-capable models on the account, it was the only fast one that made the right tool call (1.2 s); Kimi, GLM and MiniMax timed out. Groq's models stay as fallbacks.
