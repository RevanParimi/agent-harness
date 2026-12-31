<h1 align="center">Agent Harness</h1>
<p align="center"><b>Let AI agents build and ship software overnight, with checks that live in code, not in the prompt.</b><br>
It runs Claude Code one task at a time, tests what it did, and pushes only what passes.</p>

<p align="center">
<img src="https://img.shields.io/badge/status-early,_one_product-f59e0b" alt="Early: runs one product">
<img src="https://img.shields.io/badge/python-3.11+-3776AB?logo=python&logoColor=white" alt="Python 3.11 or newer">
<img src="https://img.shields.io/badge/shell-bash_+_tmux-4EAA25?logo=gnubash&logoColor=white" alt="Bash and tmux">
<img src="https://img.shields.io/badge/agent-Claude_Code-8b5cf6" alt="Claude Code">
</p>

<p align="center">
<a href="#the-guards">Guards</a> ·
<a href="#what-we-have-measured">Evidence</a> ·
<a href="#set-up">Set up</a> ·
<a href="docs/OPERATING.md">Operating guide</a>
</p>

<img src="docs/images/how-it-works.svg" width="100%" alt="A task goes from the queue to a fresh session, a test that proves it, an independent check, a secret scan, the full suite and a push window. If a check fails, nothing is pushed.">

## Why it exists

| Left alone, an agent will | The harness |
|---|---|
| say "done" when it is not | looks at the effect: did tests run, did the push arrive, is that commit live? |
| write a test that proves nothing | takes the change out again; the test must then fail |
| approve its own work | gives the diff to a fresh reviewer |
| lose the thread in a long chat | opens a new session for each phase and hands over in files |
| repeat a failing idea all night | stops it at the third try and records the question |

## The guards

Each is code outside the model, and each has its own tests. A rule in a prompt can be forgotten.

| Guard | What it stops |
|---|---|
| [`proof.py`](proof.py) | A fix or feature with no test that fails without it |
| [`prepush-suite.sh`](prepush-suite.sh) | A push whose exact commit has not passed the full suite |
| [`scan_secrets.py`](scan_secrets.py) | A key or password in a commit or a push |
| [`pretool_bash.py`](pretool_bash.py) | Force pushes, deletes outside scratch folders, destructive production commands |
| [`effect_check.py`](effect_check.py) | Believing a test run, push or deploy that did not happen |
| [`three_tries.py`](three_tries.py) | A fourth attempt at the same error |
| [`context_budget.py`](context_budget.py) | A session that grows past its context budget |
| [`taskguard.py`](taskguard.py) | A runaway command using up the machine's processes |

<details>
<summary><b>Three that came from real failures</b></summary>

| Date | What happened | What stops it now |
|---|---|---|
| 9 Dec 2026 | A session waited 2 h 45 min for a program to end. Its own wait command matched the name it was looking for | That kind of wait is refused, and old ones are ended |
| 26 Dec 2026 | A browser test left its pages open: 587 tasks on a machine that allows 1,000 | The task guard ended them |
| 30 Dec 2026 | A note 8 bytes over its size limit failed a push after half an hour of tests | Size is checked first, in a second |

</details>

<details>
<summary><b>What happens when a session stops</b></summary>

```mermaid
flowchart LR
    S[Session's turn ends] --> Q{Why?}
    Q -->|done| N[Next phase]
    Q -->|usage limit| W[Retry every 30 min] --> S
    Q -->|sign-in problem| X[Stop and record it]
    Q -->|question for the owner| P[Phone alert]
    Q -->|no word for 15 min| R[Free stale waits, remind] --> S
```

</details>

## What works today

| | State on 31 December 2026 |
|---|---|
| ✅ **Live** | Runner · all guards above · pushes in job-free windows · status page · usage log · daily triage of production errors |
| 🟡 **Built, only watching** | A Python decision core beside the Bash runner · time and token estimates |
| ⬜ **Planned** | The Python runner takes over · a second product · other coding agents |

> [!NOTE]
> **Not ready to install elsewhere.** Many files still hold the paths of the machine it grew up on, and it
> has run one product: [StockAgent](https://github.com/RevanParimi/StockAgent). Read it for the ideas and
> the code; expect to adapt it.

## What we have measured

| Question | Answer so far |
|---|---|
| Has it done real work? | 658 phases logged from 17 November to 31 December 2026, on a product in production |
| Do the command rules get in the way? | Replayed over 47,528 past commands, they refused 56, with one known false alarm (10 December 2026) |
| Does a leaner start save tokens at equal quality? | **Not proven**, so every session still gets the full setup |
| How many bad changes still get through? | **Not known yet** |

## Set up

You need Linux, Bash, tmux, Git, Python 3.11 or newer, and Claude Code signed in. The harness's Python
uses only the standard library.

1. Copy [`harness.toml.example`](harness.toml.example) to `harness.toml` in your product's repository and
   commit it. Every setting is required, and a mistyped one stops the start.
2. Replace the paths that are still fixed. This lists them:

```bash
grep -n "/home/coder" *.py *.sh *.json protocol.md
```

3. Point the harness at your repository and start it:

```bash
export AUTOPILOT_REPO=/path/to/your/product
./autopilot.sh start 1      # one phase, then stop
./autopilot.sh status
```

> [!WARNING]
> Sessions run without permission prompts, and a passing commit is pushed to `main`. Use a machine and an
> account you can afford to lose, and keep production credentials off it until you trust the setup.

<details>
<summary><b>Main commands</b></summary>

| Command | Does |
|---|---|
| `autopilot.sh start [N]` | Runs up to N phases (6 if not given) |
| `autopilot.sh status` | What runs, what waits, the last phases with their token use |
| `autopilot.sh stop` | Lets the phase finish, then stops |
| `autopilot.sh stop now` | Stops at once; the conversation is kept |
| `autopilot.sh proof` | Checks that each change has a test that fails without it |
| `autopilot.sh suite start COMMIT` | Runs the full suite on one commit, in a clean copy |
| `autopilot.sh page` | Starts the status page |

All of them: [operating guide](docs/OPERATING.md).

</details>

<details>
<summary><b>Files</b></summary>

```text
autopilot.sh        the runner: opens sessions, retries, pushes
protocol.md         what each session is told
settings.json       which guards are attached to a session
agents.json         the independent reviewer
config.py           reads the product's harness.toml
decide.py           the next runner's decisions, compared with today's
agentlog.py         collects every session's calls and tokens in one database
est_*.py            time and token estimates
bench*.py replay.py research tools
ui/                 the status screens
tests/              unittest files, one or more per part
```

</details>

## Learn more

| To understand | Read |
|---|---|
| Every command, hook and setting | [Operating guide](docs/OPERATING.md) |
| What the usage log holds | [Logging](LOGGING.md) |
| How estimates are made and judged | [Estimator](docs/ESTIMATOR.md) |
| How sessions are briefed | [Protocol](protocol.md) |

## Security and licence

- **The guards stop mistakes, not an attacker.** They are not a sandbox.
- **Problems and ideas** are welcome as [issues](https://github.com/RevanParimi/agent-harness/issues). Never post
  a key or the details of a security hole there; ask for a private contact.
- **Licence:** all rights reserved. The source is published to be read, so code contributions are not
  accepted for now.
- Not made or endorsed by Anthropic. Claude Code is Anthropic's product.
