# Build plan

Finish and deploy each phase before starting the next. If time runs short, cut from the bottom.

**Commit and push every day, starting today.** The submit checklist asks for a public repo "with commits across the 5 days". 21 and 22 Dec are gone, so commit on each day from 23 to 27 Dec.

**Quality gate after every phase**
1. `uv run ruff check . && uv run mypy app && uv run pytest` pass
2. `/ponytail-review` on the changes, keeping the protected checks in `CLAUDE.md`
3. Security findings fixed
4. Asha explains the new code in her own words; unclear code gets simplified
5. Commit, push, check the live URL

## Phase 0: foundation (Wed 23 Dec, evening)
- [ ] Finish `docs/SETUP.md`: Neon done; Gemini and Groq keys still to add
- [x] `.gitignore` covers the AI-tool folders and `*:Zone.Identifier` files before the first commit
- [x] Settings, tables, seed, `/healthz` (seed: 120 restaurants, 3,000 dishes on Neon production)
- [x] Push the public repo and deploy (Render, Singapore; `/healthz` live)

**Check:** the seed reports 120 restaurants and 3,000 dishes, and `/healthz` answers on the live URL.

## Phase 1: rules and commerce (Thu 24 Dec)
- [x] `rules.py`, tests first
- [x] Sign-up, login, profile, tokens, `/api/eval/token`
- [x] Search, menu, cart, preview, place, track, cancel

**Check:** every "must be covered" test in `CLAUDE.md` passes.

## Phase 2: MCP server (Thu 24 night to Fri 25 Dec)
- [x] 8 tools with typed inputs and outputs, bearer auth
- [ ] Works in MCP Inspector and one real client; save screenshots
- [x] Trap tests over MCP: allergen, diet, budget, injection

**Check:** a fresh eval token completes an order on the live URL.

## Phase 3: Genie (Fri 25 to Sat 26 Dec)
- [x] Agent loop as an MCP client, streaming, tool trace
- [x] `constraints.py` and `gate.py`, tests first
- [x] Web page: login, chat, live cart; usable on a phone

**Check:** "make it two" and "swap it for something less spicy" work on the live URL.

## Phase 4: evals (Sat 26 Dec)
- [x] Runner for all 40 intents (plus 11 extra)
- [ ] Fix real causes; log them in `EVAL_LOG.md`
- [ ] One full run on the deployed model, within its daily limit

**Check:** another person could reproduce the README numbers.

## Phase 5: bonuses (Sat 26 night to Sun 27 Dec, 2 PM)
- [ ] B1 Hinglish, with evals
- [ ] B3 suggestions and "my usual"
- [x] B2 voice
- [x] G3 live tracking
- [ ] B4 group orders, only if everything above is live

## Phase 6: submit (Sun 27 Dec, from 2 PM)
- [ ] README, ARCHITECTURE, test logins, AI usage log
- [ ] Rate limits (done); uptime monitor running
- [ ] Incognito test; secret scan of the repo and its history
- [ ] Write "What you built, in 3 lines" (600 characters at most). The AI interview starts from it
- [ ] Practise the walkthrough aloud
- [ ] Open both links in a private window one last time. **Links lock on submission**
- [ ] **Submit by 8 PM**

## Walkthrough questions to prepare
1. Why does the confirmation ID live in code?
2. How does the agent decide to ask or act?
3. Which eval failed, and what changed?
4. What if two `place_order` calls arrive together?
5. What stops an injected description from changing the address?
6. Why is the profile budget soft but "under 300" hard?
