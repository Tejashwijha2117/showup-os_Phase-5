# SHOWUP OS — Phase 5 integration and verification

## What changed

The original Phase 4 FastAPI + SQLite + HTML/CSS/JS application is retained. No Lovable, database migration, slide creation or additional project phase is involved. Historical records are unchanged. Locked targets remain 2,050 historical, 2,190 downside, 2,420 base, 2,600 stretch and ₹300,000 budget. All future plan values are modeled, not actual event outcomes.

The copilot uses **real Gemini function calling** over typed, allowlisted analytical tools. It does not fine-tune on the workbook. It queries the same imported data and deterministic forecast logic used by the dashboard, and returns exact tool evidence alongside the model's explanation. Model prose is probabilistic and must still be reviewed. There is no hardcoded runtime fallback; a missing key or provider error is displayed as an error.

## Activate on the existing Render service

1. Create or obtain a Gemini API key at https://aistudio.google.com/apikey. Check the model access, quota and billing terms for your account. Never paste the key into source code, a GitHub commit, or an evaluator-visible screenshot.
2. Download/extract the Phase 5 ZIP. In your existing GitHub repository, replace the application source files with the updated versions. Include `copilot.py`, `engine.py`, `app.py`, `index.html`, `schema.sql`, `render.yaml`, the updated tests and guides. Keep the repository root structure unchanged. The bundled `showup.db` is a clean demo seed. **If you have locally edited data that you want to retain, back it up and keep your existing database instead**; the new tables are created automatically on startup. The new seed is not a copy of any edits made on the hosted service.
3. In Render Dashboard > existing showup-os service > Environment, add:
   - `GEMINI_API_KEY` = your real key (secret, required for AI)
   - `GEMINI_MODEL` = `gemini-3.5-flash-lite` (default; alternatively choose a supported function-calling model available to your project)
   - `SHOWUP_PASSWORD` = strong unique reviewer password (recommended; username `reviewer`)
   - `COPILOT_HOURLY_LIMIT` = `60` (default workspace-wide chat-turn quota; adjustable)
4. Redeploy the existing service from the updated GitHub branch. No new Render service is needed. Build `pip install -r requirements.txt`, start `uvicorn app:app --host 0.0.0.0 --port $PORT`.
5. Open https://showup-os.onrender.com/ after deployment succeeds. Click AI Copilot. The status shows configured vs not configured; configuration alone does not prove provider availability. Ask the first demo question to verify successful live execution.
6. If authentication is enabled, share the reviewer credentials privately with the evaluation team. Public access without a password exposes a shared editable demo and can consume your model quota. The hourly limit is a coarse guard, not production multi-user access control.

The public URL was observed serving the Phase 4 frontend before this code update. We have not changed the user's GitHub repository, Render environment, or deployed application. Those actions require the user's access.

### Local setup (optional)

Install dependencies using `python -m pip install -r requirements.txt`. Set the secret in your current terminal (do not commit it):

- PowerShell: `$env:GEMINI_API_KEY = "YOUR_KEY"`
- macOS/Linux: `export GEMINI_API_KEY='YOUR_KEY'`

Then `python app.py`; open http://127.0.0.1:8000. If a real key is absent, all non-AI screens remain functional and chat returns HTTP 503 with a configuration message.

## Architecture

```mermaid
flowchart TD
 U[Copilot drawer: question + date/campaign context] --> C[FastAPI chat endpoint]
 C --> L[Gemini: select approved tool]
 L --> V[Pydantic validation and allowlist]
 V --> E[engine.py + parameterized SQLite reads]
 E --> R[Exact tool result]
 R --> L
 L --> A[Answer + expandable evidence]
 V --> P[Task proposal: draft only]
 P --> B[Explicit confirm or decline in browser]
 B --> W[Separate confirmation endpoint]
 W --> T[Atomic task write + audit; single-use token]
 T --> D[Refreshed Execution board]
```

The model receives aggregate results, selected campaign/task metadata, and recent conversation text. It never receives raw person rows or database credentials and cannot execute SQL or write directly to the application. `copilot_sessions` stores a limited conversation history (12 messages, 24-hour expiry); `copilot_proposals` stores drafts with session-bound random token hashes and a 15-minute confirmation window. Confirmation checks the exact previously proposed task, rejects replay and stale updates, and updates the task and audit in one SQLite transaction. The model is deliberately not offered a confirmation/write tool: only the user's separate confirm action can persist a task. Declining does not write a task. Completing a task does not create outcomes.

`copilot_requests` implements a coarse workspace quota for configured-model chat requests. Gemini calls use a fixed HTTPS host, server-held API key, and configurable model ID. The model's function-call content (including thought-signature metadata if provided) is returned intact with function results within the same turn. No live key is bundled.

## Approved analytical tools

| Tool | Function / source |
|---|---|
| get_growth_summary | Historical snapshot plus live forecasts and target gaps; shared engine and current plan |
| get_funnel_metrics | Person-level stages, conversions and leakage |
| compare_campaigns | Historical campaign and cumulative date comparisons; exact event deltas |
| get_campaign_details | Current planning campaigns, contributions, iCPA, decisions and thresholds |
| get_historical_snapshot | As-of-date eligible records and effective target version |
| get_budget_status | Net historical spend, planned allocations, simulated spend and headroom |
| identify_bottlenecks | Ranked forecast shortfalls, historical leakage and cohort metrics |
| calculate_forecast | Read-only sensitivity to budget, time, team, rates, paid cut and peak-day share |
| simulate_budget_reallocation | Read-only budget transfer between planned campaigns; rejects transfers beyond unspent allocation |
| get_experiment_status | Current experiment observations, minimum sample and decision |
| get_open_tasks | Campaign-linked tasks and open-task count |
| get_metric_definition | Metric formulas, source, interpretation limits |
| get_data_quality | Raw versus clean counts, duplicates and verified admission rows |
| get_attendance_breakdown | Daily unique attendance, cross-day overlap, repeated admissions |
| get_engagement_metrics | Unique engagement people, registration-start set difference, nurture ratios |
| get_marketing_ledger | Gross debits, dated credits and net spend |
| propose_task | Validated task draft, existing ID required for update; no direct task write |
| insufficient_data | Explicit limitations and missing evidence |

API endpoints: `GET /api/copilot/status`, `POST /api/copilot/chat`, `POST /api/copilot/confirm`. The existing dashboard, tasks, historical, scenario and experiment endpoints remain intact. The LLM is asked to use tools every turn; an answer without successful tool evidence is rejected. Tool results are displayed under each answer. Users can inspect actual dates, IDs, sources and values without trusting the narrative blindly. Planning calculations and derived historical metrics are in `engine.py`. Some planning metadata assembly is in `copilot.py`; no duplicate forecast algorithm exists.

## Three-minute evaluator workflow

Start from clean demo data. Set the historical filter to 20 Apr 2025 and all campaigns; select all planning campaigns in the drawer.

1. Ask **What are our historical verified attendees and current base/stretch forecasts?** Expect 2,050 historical, 2,420 base, 2,600 stretch. Expand evidence.
2. Close the drawer, open Campaigns and edit the Campus Cohort Commitments experiment. Enter signal **8**, sample **5**, status Running and keep guardrail passing. Save. Observe base 2,356, campus contribution 128 and projected iCPA ₹171.875, STOP. This is simulated pilot evidence, not a real test result.
3. Reopen Copilot in the same conversation. Ask **Why is our base target now at risk?** Expect campus shortfall 64 (192 planned −128 modelled), base forecast 2,356, STOP. No unsupported causal diagnosis.
4. Follow up **Compare that bet with Verified Referral Pods. Which should I investigate or test next?** Expect current campus STOP and referral TEST unless data changed. The copilot should not automatically scale an untested referral campaign.
5. Ask **Create a high-priority task for B3 titled Investigate campus yield, assign Campus lead A, due 2027-02-02, completion criteria Review five campus pilot records and identify activation bottlenecks.** Inspect proposed task; no record yet.
6. Click **Confirm & save**. Open Execution, find the saved task. Refresh; it remains. Mark it Done and verify synthetic attendance does not change.
7. Ask **How many of the missed campus students did not attend because of metro delays?** Expect insufficient data; there are no travel mode or no-show reason fields. Recommend a survey or structured reason collection, not a fabricated count.
8. Optionally ask **What happens if 80% of attendees choose the busiest day? Do not apply the change.** Stretch forecast is capped at 2,375 with an infeasibility warning. Live plan stays unchanged.

The offline integration suite executed an equivalent complete changed-data workflow with a scripted provider and actual DB/engine calls, including a new client reading the saved task. This is API-level verification; the live browser/model demonstration must still be run after deployment.

## Verification and interpretation

Run the offline suites in the extracted project folder:

```bash
python test_app.py
python test_copilot.py
```

These tests copy the supplied DB into temporary directories. No network model call is required. 19 Phase 4 regressions and 36 new Phase 5 tests passed in the sandbox (see TEST_RESULTS.txt). The scripted-provider tests exercise actual FastAPI endpoints, actual tool execution and SQLite persistence; scripted text only exists in test files. The transport test checks request shape, tool result forwarding and signature preservation using a mocked HTTP response. It is not proof that a real Gemini service has accepted the payload.

To evaluate the live LLM, set a real API key locally and run:

```bash
python live_copilot_eval.py
```

This runner sends **24 natural-language questions** to the real Gemini API using an isolated copy of the database. It includes changed data, follow-up context, unsupported questions, budget constraints, genuine task confirmation, duplicate check-ins, cross-day attendance and vendor credits. It writes `LIVE_EVAL_RESULTS.json` with expected values, actual tool evidence, response prose, confirmation checks and latency. Some evidence checks deliberately require a specific tool; if Gemini chooses an alternative correct tool, review the result rather than treating that as numerical failure. The runner can consume model quota or incur charges. Do not commit the resulting chat logs if they contain private task or user information.

### Human review rubric for live output

For each response score 0/1 on: (1) numerical correctness against expected SQL/arithmetic evidence, (2) correct source/date and historical-vs-forecast labeling, (3) follow-up context and relevance, (4) actionable recommendations respecting constraints, (5) uncertainty/causality discipline. Independently inspect the answer text, not merely the attached evidence. For writes, also verify no task is created before confirmation, exactly one after confirmation, and no outcome record is fabricated. Record latency from the live runner; sandbox timing with a scripted model excludes network and model inference and must not be reported as live latency.

## Known limitations and blockers

- No Gemini key was available in the execution environment, so live model tool selection, actual generated prose, recommendation quality and provider latency were not verified. The live runner exits explicitly with NOT RUN when no key is set. No fabricated live score is included.
- The browser navigation test was blocked with ERR_BLOCKED_BY_ADMINISTRATOR, so JS syntax and HTTP routes were verified but the complete UI workflow must be tested manually on Render.
- The current Render service has not been upgraded automatically. Commit the new source and configure the environment as above.
- Render free storage is ephemeral; SQLite writes survive browser refresh but may be lost after service restart/spin-down/redeploy. For durable cloud persistence use an appropriate persistent disk with SHOWUP_DB, or retain backups. The existing user-selected SQLite stack is preserved.
- Forecast sensitivity is intentionally bounded by the locked plan, not a causal experimental model. Transfers above full planned funding do not magically increase contribution. Budget and time constraints can make projected demand infeasible; the tool exposes flags rather than silently claiming a feasible outcome.
- No unrestricted SQL, row-level private data access, automatic campaign changes or task writes by the model. Supported tools cover common and several unfamiliar analytical queries; unsupported data or combinations should be acknowledged, not guessed.
- The workspace is a shared reviewer demo, not multi-tenant production software. Session history is persisted in SQLite and old records are cleaned on later successful requests; the provider receives question text and returned aggregate/task context. Avoid entering sensitive real-world data.

## References

- Original RISA Labs Growth APM Assignment and Attendee Dataset (provided by candidate).
- Gemini function calling: https://ai.google.dev/gemini-api/docs/function-calling
- Model availability and deprecations: https://ai.google.dev/gemini-api/docs/models and https://ai.google.dev/gemini-api/docs/deprecations
- Render free services and storage: https://render.com/docs/free and https://render.com/docs/disks
