# recon-engine

A batch reconciliation and exception-handling tool for payments operations — the control check, the matching pass, and the queue of things a human has to look at, built the way that loop actually runs in a bank's back office.

This is a self-directed project, built on my own time and not for an employer. Every batch, every counterparty, every broken row in it comes out of a seed script with a fixed random seed — nothing in this repository has ever touched a real account or a real transaction.

![Exception queue](docs/queue.png)

Live at [recon-engine-1p48.onrender.com](https://recon-engine-1p48.onrender.com). It's on Render's free tier, which means the instance spins down after idling and the first request after that takes around 50 seconds to answer while it wakes back up. That's Render's billing, not the app being slow — once it's up, every page on it loads like the screenshot above.

## What it does

FastAPI serves it, SQLite holds it, Jinja2 renders it server-side, and the only JavaScript in the browser is vanilla — table navigation, the guided tour, the assistant panel. No frontend framework, no build step, no bundler to keep working.

A batch arrives with an expected row count and an expected total, the two numbers any ops team gets handed alongside the file itself. The control check in `app/control.py` compares those against what's actually in the batch. If either number is off, the batch is marked stopped and matching refuses to run against it — full stop, not a warning. If it ties out, `app/engine.py` runs a five-rule, confidence-ordered pass over the debits and credits, pairing whatever it can. Everything left over becomes a break, classified into one of six fixed types, given a severity from its dollar value, and handed an SLA clock. Breaks move through a small state machine — open, investigating, escalated, resolved, closed — with a hard supervisor gate above a dollar threshold. Every control run and every state change writes a row to an append-only events table. The exception queue exports to Excel with one click. A seed script (`scripts/seed.py`) generates the only data this app has ever seen.

There's also an onboarding overlay, a seven-step guided tour, an in-app guide page, and a small assistant panel that answers plain-English questions about the screen you're on and can read its answer aloud through ElevenLabs. None of that touches reconciliation logic. It explains the app. It is not the app.

## Why this project

I built this against RBC's 2027 Summer Student Technology & Operations posting for an Operations Associate, which describes, almost line for line, the batch-processing-and-exception-handling loop this repository implements. I'd rather show the system that shape of work implies than write a paragraph claiming I understand it.

| What the role asks for | What's actually in this repo |
|---|---|
| High-volume batch processing with no tolerance for silent error | Control check hard-stops any batch whose count or total doesn't match before matching ever runs (`app/control.py`) |
| Investigating and clearing exceptions against a clock | Fixed break taxonomy, severity-driven SLA, exception queue sorted oldest-due-first (`app/engine.py`, `/queue`) |
| Escalation and approval discipline | State machine refuses `escalated` above a $5,000 threshold unless the role is supervisor (`app/main.py`) |
| Audit and record-keeping | Append-only `events` table — every control run and every transition, nothing ever updated or deleted (`app/models.py`) |
| Reporting results to the business | Dashboard with match rate, open exposure, and aging buckets; one-click Excel export (`app/export.py`) |
| Clear, plain-language process documentation | In-app guide, onboarding copy, and a runbook written for someone who has never seen the tool (`app/templates/guide.html`, `runbook.html`) |

## Control check

`control.py` does one thing: it counts the rows actually in a batch, sums their `amount_cents`, and compares both against the `control_count` and `control_total_cents` the batch was created with. Match on both and the batch becomes `validated`; miss on either and it becomes `stopped`, with the exact count delta and total delta written into the event payload so whoever looks at it later doesn't have to recompute what went wrong. `engine.reconcile()` checks the batch's status before it does anything else and raises if it isn't `validated` or already `processing` — there's no code path that lets a stopped batch reach the matcher by accident.

## Match pipeline

Four rules run in this order, strictly — whichever fires first on a given pair wins, and nothing downstream gets a second look at a debit or credit already claimed. A fifth pass picks over whatever the four leave behind.

| Rule | Score | Criteria |
|---|---|---|
| EXACT | 100 | Same amount, same value date, identical transaction reference |
| REF_NORM | 95 | Same amount, same value date, references equal once punctuation and case are stripped |
| TOLERANCE | 85 | Amounts within 5 cents, same value date, references at least 90 on a RapidFuzz ratio |
| DATE_WINDOW | 75 | Same amount, value dates within 2 days, same counterparty |
| SPLIT | 70 | One credit equals the sum of exactly two debits sharing its counterparty and value date |

SPLIT isn't part of the ordered loop above it — it's a second pass that only runs against whatever EXACT through DATE_WINDOW didn't claim, and it only ever looks for a pair. Three debits summing to one credit go unmatched and end up in the queue as two orphans and a near-miss, not a three-way split. That's a real gap, not an oversight I'm hiding.

## Break taxonomy

Six types, decided in order inside `_classify()` — the first check that matches wins, and the order itself is part of the logic:

- **duplicate** — another item in the same batch shares its reference, amount, and date.
- **cutoff_violation** — the value date falls after the batch's own cutoff.
- **missing_counterparty** — there's no counterparty on the item at all.
- **rounding** — still unmatched, but within 5 cents of something also still unmatched on the other side.
- **orphan_debit** / **orphan_credit** — nothing above applies; this is the catch-all, split by which side the item sits on.

Severity comes straight from the item's value: $5,000 or over is high with an 8-hour SLA, $500 or over is medium at 24 hours, anything below that is low at 120 hours. The $5,000 figure isn't a coincidence — it's the same constant, `ESCALATION_CENTS`, that gates the supervisor approval below.

## State machine

| From | To | Requires |
|---|---|---|
| open | investigating | none |
| investigating | escalated | supervisor role, enforced above the $5,000 threshold |
| investigating | resolved | a resolution note |
| escalated | resolved | a resolution note |
| resolved | closed | none |

Be clear about what "requires" means here. The supervisor gate is the one rule the server actually enforces — try to escalate a break over threshold without the supervisor role selected and the transition comes back a 403, no way around it. The note requirement is policy, stated in the runbook, not code: the `note` form field defaults to an empty string and `transition()` accepts it happily either way. I'd rather say that plainly than let the table imply a validation that doesn't exist.

## In-app guide

`/guide` walks the whole loop in five steps and glosses all six break types in one sentence each — it's the complete list; the classifier produces nothing else. A first-visit overlay (gated on a `recon_onboarded` flag in local storage, so it asks once) and a seven-step guided tour cover the same ground screen by screen. An Ask panel sends plain-English questions to OpenAI and can read the reply back through ElevenLabs if you click play — nobody is forced to listen to anything. If `OPENAI_API_KEY` or the ElevenLabs variables aren't set, the assistant says so in plain text and chat still answers without voice; reconciliation itself never notices either way.

## Data dictionary

| Table | Columns | Notes |
|---|---|---|
| `batches` | id, batch_ref, source, value_date, cutoff, control_count, control_total_cents, status | status: received, processing, validated, stopped, complete |
| `items` | id, batch_id, txn_ref, side, account_ref, counterparty, amount_cents, value_date, channel, raw_row, status | side: debit/credit; status: unmatched, matched, break |
| `matches` | id, debit_item_id, credit_item_id, rule, score, matched_at, matched_by | one row per paired debit and credit |
| `breaks` | id, item_id, type, severity, state, owner, opened_at, sla_due_at, closed_at, resolution_note | state is the five-step machine above |
| `events` | id, entity, entity_id, actor, action, payload_json, created_at | the audit trail — append-only, nothing updates or deletes a row here |

Every amount is an integer count of cents. There is no float anywhere near money in this schema.

## Run locally

```
git clone https://github.com/Quantum0uasar/recon-engine && cd recon-engine
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/seed.py          # 12 batches, 200 rows each, 5% injected error rate, seed 42 — deterministic
python scripts/run.py           # runs the control check and reconcile across every seeded batch
cp .env.example .env   # optional, assistant only: OPENAI_API_KEY + ELEVENLABS_API_KEY + ELEVENLABS_VOICE_ID
uvicorn app.main:app --reload
```

Then open `http://127.0.0.1:8000/batches`. The assistant and voice are optional — set `OPENAI_API_KEY`, `ELEVENLABS_API_KEY`, and `ELEVENLABS_VOICE_ID` in a `.env` file if you want them; without those three, the rest of the app behaves exactly the same. `scripts/seed.py` also takes `--batches`, `--rows`, `--error-rate`, `--seed`, and `--reset` if you want a different shape of synthetic data. `scripts/boot.py` is what Render actually runs on startup — it seeds only if `data/recon.db` doesn't already exist, reconciles everything, then starts uvicorn, which is why the live demo already has data the first time you load it.

## Tests

```
pytest tests/ -q                          # 53 passed
node --test tests/audio.test.mjs          # 11 passed
```

`test_control.py` and `test_engine.py` cover the control check and every rule in the match pipeline, including the classification order in `_classify()`. `test_assistant.py` mocks the OpenAI client and the ElevenLabs HTTP call directly — no test in this suite reaches either provider or spends a credit. `audio.test.mjs` fakes the browser's `Audio` element to check the shared controller: one clip playing at a time, Voice Off actually stopping sound, a stale response never overwriting a newer one.

## Design decisions

Control before match isn't a step in the pipeline, it's the reason the pipeline is trustworthy at all. A batch that doesn't tie out has no business anywhere near a matching heuristic — every break that heuristic produces downstream becomes a person's problem, and a person burning SLA time on a break caused by someone else's transposed total is waste with no audit value. The trade-off is blunt: one bad control check halts an entire batch, on purpose, even if 199 of 200 rows in it are fine.

Matches carry a rule name and a score instead of a boolean. "matched: true" tells an auditor nothing six months later. "TOLERANCE, 85" tells them the amounts were within 5 cents, the value dates lined up, and the references were close enough on a fuzzy ratio — which is the sentence they're actually going to ask for. The cost is that rule order is now load-bearing: move TOLERANCE ahead of REF_NORM and you change which matches get made, not just how they're scored.

The break taxonomy is six fixed types, not a free-text reason field. `_classify()` is an ordered chain of checks ending in a catch-all, which means it's honest about where its knowledge stops — anything it doesn't specifically recognize lands in `orphan_debit` or `orphan_credit` rather than getting mis-labeled as something more specific than the data supports. The trade-off is that a cause the taxonomy didn't anticipate just looks like a generic orphan, which is a real loss of information.

Every amount is an integer count of cents, everywhere, with no exception. It costs a `%.2f` and a division by 100 on every single display line. What it buys is that summing a few hundred rows never drifts by half a cent the way floating point money eventually does.

The audit trail is append-only by convention — no code path in this app issues an `UPDATE` or `DELETE` against `events`. If a transition was wrong, the fix is another event describing the correction, not a rewrite of history. That's slower to look at than a status column, and exactly as fast as you want it to be when someone asks what actually happened.

Speech is resolved server-side from an id, never from client-submitted text. `/speak` takes a `(source, id)` pair, looks up text this server already wrote — a tour step or a cached reply — and reads that aloud. It can't be handed arbitrary text to narrate. ElevenLabs characters cost real money, and an endpoint that reads back whatever a client sends is an open invitation to spend someone else's budget; this one isn't that.

## What I would do differently

SQLite is a toy choice for this. It's one file with one writer at a time, which is fine for a demo serving itself off Render's free disk and not fine the moment two people click Reconcile on the same batch at once. A real version runs Postgres, with actual row-level locking on the batch under reconciliation.

Role is a form field, not a session. The dropdown on the transition form that says "analyst" or "supervisor" is exactly as trustworthy as whatever the browser sends, which is to say not trustworthy at all. It's a placeholder for a real login, where the supervisor check runs against who's actually signed in instead of what a `<select>` happened to say.

The taxonomy is fixed, not configurable. Six types, hardcoded into an if/elif chain where order matters — duplicate beats cutoff, cutoff beats missing-counterparty — and no ops team gets to add a seventh type for whatever their book throws at them without a code change and a redeploy.

No real bank file format is supported. Seed data goes from a Python dict straight into SQLite; there's no MT940, no BAI2, no ISO 20022, no parser for anything a core banking system would actually hand you. Calling this reconciliation is accurate. Calling it ingestion is not, because there isn't any.

## Notes from building it

Pipeline order matters more than any single rule does. Early on I had TOLERANCE running before REF_NORM and watched one seeded batch's break count drop by roughly a dozen rows that TOLERANCE was claiming on a loose fuzzy match, where REF_NORM would have made the same pair honestly once the punctuation was stripped. The first rule that fires wins. Get the order wrong and a weaker rule eats matches a stronger one earned.

Control-before-match is the entire design, not a precondition to it. Every line of `reconcile()` after the status check assumes the book already ties out. Pull that assumption and the whole function is reasoning about numbers it has no right to trust.

Auditable scores beat a boolean for the same reason a ledger beats a diary: you can reconstruct the reasoning later without asking anyone to remember it. "Matched: true" answers nothing. "TOLERANCE, 85" answers exactly what an auditor is going to ask.

At ten times the seeded volume, the matcher breaks before the UI does. TOLERANCE, DATE_WINDOW, and SPLIT all compare debits against credits in nested loops — fine at roughly a hundred of each per batch, not fine at a thousand. SQLite's single-writer lock would be the second problem, not the first.

## Limitations

Every number in this app is synthetic, produced by `scripts/seed.py` with a fixed seed. No real bank file format is read or written. SQLite means one writer at a time, not a concurrency story. There's no authentication and no session — role is a form field, trusted at face value. The exception queue caps at 300 rows and a batch's item view caps at 60, which is fine for seeded data and would need real pagination against a live book. Rate limiting and usage caps on the assistant live in process memory, which the code itself notes resets on restart and doesn't coordinate across more than one worker. SPLIT only ever finds exactly two debits summing to one credit — no three-way splits.

## Roadmap

A real ingestion path, starting with a plain CSV from an actual core system and working toward MT940, instead of only accepting rows already shaped like the schema. Postgres behind `models.py`'s existing interface, so two people reconciling at once doesn't mean one of them waits on a file lock. Real sessions and roles, with the supervisor gate checked against who's signed in. A configurable taxonomy and rule set, so an ops lead can adjust it without a redeploy. N-way SPLIT matching, and a harder look at whether TOLERANCE and DATE_WINDOW should be allowed to compose instead of racing each other for the same pair.

## License

MIT License

Copyright (c) 2026 Jaideep Singh

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
