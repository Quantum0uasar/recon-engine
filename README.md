![Exception queue](docs/queue.png)

Write README.md for this repository, in the voice of a staff engineer with thirty years in the field who has shipped real payments and settlement systems and has no patience for marketing copy.

You are writing as the author of the code. First person is allowed and encouraged where it shows judgment. Read the actual repo before writing — app/, scripts/, tests/, render.yaml. Do not invent features, numbers, or files. Write README.md directly; change nothing else; do not commit.

WHAT THE PROJECT IS
recon-engine, a batch reconciliation and exception-handling app for payments operations. FastAPI, SQLite, Jinja2, vanilla JS. Control-total validation before matching, a five-rule confidence-ordered match pipeline, a fixed break taxonomy, SLA clock, state machine with supervisor approval above a threshold, append-only audit trail, Excel export. Seeded synthetic data. Self-directed project modelled on the batch loop in bank operations roles and built against RBC's 2027 Summer Student Technology & Operations — Operations Associate posting. Live on Render.

WHAT IT CONTAINS
- Control check: expected count and total compared to actual rows; any delta sets the batch to stopped and matching refuses to run.
- Rules in strict order: EXACT 100, REF_NORM 95, TOLERANCE 85 (5 cents, fuzzy ≥90), DATE_WINDOW 75 (2 days, same counterparty), SPLIT 70 (credit equals sum of two same-counterparty debits).
- Taxonomy: duplicate, cutoff_violation, missing_counterparty, rounding, orphan_debit, orphan_credit. Severity by value; SLA 8/24/120 hours.
- State machine open → investigating → escalated → resolved → closed, supervisor required above threshold, every transition to an audit log.
- Guided tour, Ask panel with on-demand ElevenLabs speech, guide page. One shared audio controller. Speech resolved server-side from ids so the endpoint can't be used as a free TTS proxy. Chat degrades to text if the voice provider fails.
- 53 Python tests, 11 Node tests, providers mocked, no credits spent.

STRUCTURE
Title and a one-line description. Live demo link with a note that the free instance takes ~50 seconds to wake. What it does. Why this project and the requirement-mapping table. Control check. Match pipeline table. Break taxonomy. State machine. In-app guide. Data dictionary. Run locally. Tests. Then the sections that actually carry weight:

- Design decisions — one short paragraph each, the reasoning, and the trade-off accepted.
- What I would do differently — real ones. SQLite single-writer is a toy choice; role as a form field is not a session; the taxonomy is fixed rather than configurable; no real bank file formats.
- Notes from building it — three or four observations a senior person would actually make. Where the pipeline order matters more than any individual rule. Why control-before-match is the whole design. Why auditable scores beat a boolean. What breaks first at ten times the volume.

VOICE RULES
Vary sentence length hard. Some very short. Some long enough to carry a real thought. Dry, plain, specific. Concrete numbers over adjectives. Occasional first person and occasional aside. Contractions fine. Let one or two sentences be blunt.

Ban: robust, seamless, powerful, cutting-edge, leverage, delve, elevate, game-changer, "in today's fast-paced world", exclamation marks, emoji, bold sprinkled through prose. No bullet list where a paragraph reads better. No sentence that would fit in any other repo's README.

HONESTY
Say plainly that data is synthetic and that no real bank format is supported. Do not imply production readiness. Do not oversell the assistant — it explains the app, it is not the product. Keep every claim traceable to code.

OUTPUT
README.md only, ready to commit. No preamble, no summary of what you did.
