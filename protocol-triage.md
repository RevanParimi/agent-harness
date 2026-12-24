
# This phase: the evening triage, and nothing else (owner, 10 Dec 2026)

This section comes before "Do exactly one phase of AGENTS.md continue" above: start no story and
continue none. The evening scheduler read production and left causes to work.

- The box check and the phase brief come first, as above. Take new lines of the owner's inbox as
  every phase does.
- Work the list as `/home/coder/project/autopilot/triage-steps.md` says: `triage-for-handoff.md`, moved to `.taken`. If a
  `.taken` file is already there, an earlier phase was cut off: work that too. Mark every cause
  with `autopilot.sh triage --handled`, put the list in HANDOFF, delete the `.taken` file.
- Records only: STATE, HANDOFF, BACKLOG, story cards. No product code and no test changes, so no
  Opus check and no NEEDS_OPUS. Run the checks the records need, commit, and leave the push to the
  window.
- **A P0** (a daily job's output stopped) gets its FIX story: the card, the STATE row with its lane
  and status `todo`, STATE `next_phase` and HANDOFF "Now". Then write its id, one a line, worst
  first, to {P0_FILE}. The runner opens a fresh session for it, on the model of its lane, right
  after this one. Write that file only for a P0; without it the runner ends here. One stock or a
  few missing from a job that otherwise finished is not a P0: a BACKLOG entry.
- End as above (summary in SESSION_LOG.md, one push, DONE). The push is the result: how many causes,
  the tasks made, how many were noise, and the P0 if there is one.
