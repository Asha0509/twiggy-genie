# Eval log

| Date | Intent | What failed | Cause | Change | Result |
|---|---|---|---|---|---|
| 27 Dec | All 51 on Groq `gpt-oss-120b` | Run stopped: replies slowed, then failed | Groq free tier: ~8,000 tokens a minute and 100 requests a day per model; one step is 4,000-5,000 tokens. Logs showed 429s | Switched the main model to Mistral Small; fallbacks tried in order with no retries; plain "model is busy" message | Next run below |
| 27 Dec | All 51 on Mistral Small (`2026-12-27T0937-mistral-small.json`) | 32/51 passed, 0 constraint violations. 5 of the 7 failures I read were "model is busy" | Mistral's free tier allows 1 request a second; a turn makes several steps back to back, so the second step got 429, and the Groq fallbacks were out of quota | Calls paced to one per 1.1 s per model | Rerun pending |
| 27 Dec | 1, h1, h2 ("order something spicy...") | Listed three options and asked "which one?"; no preview | The prompt allowed asking whenever several dishes fit, so "order" was treated as "show me" | Prompt: when the user asks to order, pick the best match (rating, then speed), add it and preview; the preview is where they change it | Rerun pending |
| 27 Dec | 11 ("make it two", empty cart) | The right question, followed by leaked `</think>` reasoning text | The Qwen fallback streams its reasoning into the reply unless told not to | Send `reasoning_format: "hidden"` to Qwen models (Groq docs) | Rerun pending |
| 27 Dec | 10 (Chinese, soy allergy) | Searched, then an empty reply | The model ended the turn without text after the tool result | If a turn ends with no text and no tool call, ask the model once more for the reply | Rerun pending |
