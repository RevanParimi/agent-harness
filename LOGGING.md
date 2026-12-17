# The harness log (owner, 10 Dec 2026)

One SQLite file, `logs/harness.db`, for the UI that comes later: metrics, summaries, and questions
with their answers. `agentlog.py` fills it from records that already exist; nothing is logged by a
model and no session spends a token on it. The evening scheduler (`evening.py`) collects every 30
minutes; `autopilot.sh status` shows how fresh it is. Times are UTC, `2026-12-10T00:33:11Z`.

| Table | One row per | What it answers |
|---|---|---|
| `sessions` | Claude session: `kind` is `phase`, `manual`, `subagent` (with `parent_id`) or `bench` (a trial's session or its subagent) | who ran, when, model, tokens by type, context at the start and peak, tool errors |
| `calls` | model call | tokens over time; the growth of a context |
| `call_cost` (view) | model call, with `usd` | cost of any slice; NULL for a model not in `prices` |
| `tools` | tool call | name, target, size in and out, seconds, error; never the output |
| `qa` | question | `asked_by` owner, runner, system or bench; the question, the last answer of that turn, its calls |
| `phases` | autopilot phase | status, model, effort, kind (`story`, `triage`, `p0`), its session |
| `bench` | top-level bench or replay session | the scratch `folder`, its `run` (`fault-056-b-A-1 a1`) and `step` (`review 1`) |
| `events` | line of `autopilot.log`, or triage read | what the harness did, in order |
| `summaries` | entry of `SESSION_LOG.md` | what was done, decided and tested, in plain words |
| `sources`, `meta` | transcript read; collector state | what failed, how fresh |

Know before you build on it:

- `sessions.cost_usd` is Claude Code's own total. It is written when a session ends (NULL until then)
  and includes the session's subagents: do not add theirs to it. `call_cost` is per session alone.
  Costs are at API prices; on a subscription they measure use, they are not a bill.
- `phases.linked`: `transcript` is exact (since 5 Dec 2026). `time` means the one session that began
  with "continue" at the phase's start. NULL: no session found.
- `qa.asked_by` owner also covers text typed into a terminal by hand. Runner prompts are `runner`.
- A session that grew is replaced whole, so reading again never doubles. Rows stay when their
  transcript is deleted (Claude Code does that after 30 days).
- Bench, replay and behaviour trials run in scratch copies (`~/work/r<10 hex>` for the bench, `~/replay-scratch/` for the other two). They
  are `kind='bench'`, in no story and no manual-chat sum; `status` and `token_report.py --cost` give
  them their own figure. `run` and `step` come from the rows in `bench-runs/`, `replay/` and
  `behaviour/`, and are NULL while a trial runs, or when no row holds its sessions' times; a name once
  held stays. Behaviour trials run before 18 Dec 2026 keep a NULL `run`: their rows name no folder and
  no end. `step` is also NULL when the row lists another number of sessions than the folder
  holds. A `run` is not one attempt: attempts that did not count (a usage limit) reuse the number, so
  group by `folder`. The bench's grader keeps no transcript: only its dollars (`grade_usd`) are
  counted, in `status`.
- `logs/raw/<account>/` has a gzip copy of each finished transcript, unredacted, for a question the
  tables do not answer.

**Privacy.** Secrets (by value for those on this box, else by shape), long login-like codes and e-mail
addresses are replaced in every stored text. The owner's words remain: the folder is 700, its files
600, and git ignores it. Never publish the file or `raw/`; a UI reads it behind a login.

**Changing it.** Change a table with a higher `SCHEMA` and a migration (a new table is made by the script
itself and needs neither); the script refuses a file of another schema rather than dropping it. `agentlog.py collect --all` reads every transcript
again, for a rule that changed; it cannot bring back what is only in `raw/`.

```sql
-- cost per day and kind
SELECT substr(c.ts,1,10) day, s.kind, round(sum(c.usd),2) FROM call_cost c JOIN sessions s USING(session_id) GROUP BY 1,2;
-- the owner's questions, newest first
SELECT asked_at, question, answer FROM qa WHERE asked_by='owner' ORDER BY asked_at DESC LIMIT 20;
```
