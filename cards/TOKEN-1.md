# TOKEN-1: cut the tokens a phase and a status question cost

Owner, 3 Dec 2026: "All a b c d e are good to go". Lane: light (operations: no buy, sell, size,
grade, ledger or access change). Serves: none of invest/hold/sell/measure directly; it keeps the
autopilot affordable, so the owner asked for it explicitly (AGENTS.md "unless the owner asks").
Queue: next after the story running at 21:00 IST on 3 Dec (FIX-042). The first phase that reads this
copies the card to docs/planning/PI-2026-09/stories/TOKEN-1.md and adds its STATE row.

## Why (measured 3 Dec 2026, SESSION_LOG 21:00 entry; counts only)

- A phase is one long turn. Median per phase (43 phases, 3 days): 259 model calls, 356K output tokens
  including thinking, 355K peak context, 55M tokens re-read. Cost grows as calls x context.
- ~100 small reads a phase (grep 39, sed 15, cat 12, STATE.json queries 9, HANDOFF 5).
- A long manual chat re-reads its whole context on every reply: "autopilot status" in a 405K chat cost
  about 2M tokens. The phone app cannot end old sessions, so owners keep using long chats.
- Measure with `python3 -I /home/coder/project/autopilot/token_report.py [days]`.

## Steps (one phase; split only if the phase grows past its budget)

A. **Status without a chat.** (1) A phone-friendly status page: `autopilot.sh status` rendered to a
   small HTML file (refreshed each minute while the runner or a tiny loop runs) and served on a fixed
   local port through code-server's proxy, like the map (`https://<code-server>/proxy/<port>/`).
   Zero tokens. If starting it at boot needs ~/devbox/boot.sh, the owner's word of 3 Dec covers adding
   one line there (as for rc-b); nothing else in ~/devbox changes.
   (2) "close my old sessions": record in CLAUDE.md section 7 that a fresh session asked this archives
   that account's idle sessions with the archive_session tool (never one that is running a phase),
   so the phone does not need an end button.
B. **Phase brief.** One script (e.g. scripts/docs/phase_brief.py) that prints, in one call and under
   ~6 KB: STATE's top fields, the selected story's STATE row (never the whole STATE), pending checks
   due or overdue today, HANDOFF's "Now" section, git status and ahead count, `autopilot.sh check`.
   The protocol tells every phase to start with it instead of separate STATE/HANDOFF queries. Tests.
C. **Batch reads (protocol rule).** In autopilot/protocol.md (and AGENTS.md's step 3 if it fits):
   read several files or sections in one command; print sections, not whole files; search once with
   all patterns; do not re-read what is already in context.
D. **Effort by lane.** autopilot.sh: light phases at "high"; decision-path build, fresh review and the
   Opus diff check stay at "xhigh". README and CLAUDE.md section 7 say so.
E. **HANDOFF back to its 8 KB rule** (AGENTS.md step 5; now 14.8 KB): move entries word for word to
   HANDOFF-archive.md, and add a check that fails when the current section passes 8 KB.

## Acceptance

- The full guarded suite and the project guards pass; no quality rule changes (tests, guards, fresh
  reviews, the Opus diff check stay as they are).
- After 5 phases on the new setup, token_report.py is run and the result recorded in the receipt
  against the baseline (259 calls / 355K peak / 55M re-read). Target: re-read per phase down 2-3x.
- The status page opens on the phone and shows the same as `autopilot.sh status`.
