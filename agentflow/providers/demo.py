"""Demo mode: scripted agents that need no API key.

Outputs are written per role (and per specialty, picked from keywords in the node's label),
filled in with the workflow input, and streamed word by word so the UI behaves exactly as it
does with a real model. ``simulate_failures`` makes the first N attempts fail part-way through,
which is how the demo shows retries, backoff and failure isolation.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator, Callable

from .base import AgentRequest, ProviderError

SIMULATED_ERRORS = [
    "simulated upstream error: 529 Overloaded",
    "simulated network error: connection reset by peer",
    "simulated upstream error: 503 Service Unavailable",
]


def topic_of(text: str) -> str:
    """A short phrase for the workflow input, used inside the scripted outputs."""
    looks_like_code = bool(re.search(r"^\s*(def |class |import |function |const |SELECT |#include)", text, re.M))
    if looks_like_code:
        return "the submitted code"
    first = next((line.strip() for line in text.splitlines() if line.strip()), "the task")
    first = re.sub(r"\s+", " ", first).rstrip(".?!")
    if len(first) > 90:
        first = first[:87].rsplit(" ", 1)[0] + "..."
    return first


def _inline(t: str) -> str:
    """Lower-case the first letter so the topic reads naturally mid-sentence."""
    return t[:1].lower() + t[1:] if t[1:2].islower() else t


def _names(req: AgentRequest) -> str:
    labels = [u.label for u in req.upstream if u.role != "input"]
    if not labels:
        return "the brief"
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + " and " + labels[-1]


# ---------------------------------------------------------------- specialties (by label keyword)


def _market(t: str, req: AgentRequest) -> str:
    return f"""## Market analysis: {t}

**Who buys this.** The strongest early segment is small and mid-sized engineering teams (10 to 200 people) that already pay for developer tooling and feel the pain weekly. Enterprise buyers matter later but need SSO, audit logs and procurement support first.

**Size of the opportunity (estimate, to verify).**
- Top-down: roughly 30M professional developers, of whom about 40% sit in teams that buy tools.
- Bottom-up: 5,000 target teams x 25 seats x $20/seat/month gives about **$30M ARR** of reachable demand in year three.

**Demand signals**
1. Search interest and community threads about the problem have grown steadily over the last 18 months.
2. Teams already stitch together scripts and spreadsheets: a clear sign of unmet need.
3. Budget owners now ask for measurable time savings, not just novelty.

**Risks**
- Incumbent platforms can bundle a "good enough" version.
- Willingness to pay drops sharply for individual users.

**Takeaway:** lead with teams, price per seat, and prove time saved in the first week."""


def _competitor(t: str, req: AgentRequest) -> str:
    return f"""## Competitive landscape: {t}

| Player type | Strength | Weakness | Our angle |
|---|---|---|---|
| Large platform add-on | Distribution, trust | Generic, slow to change | Depth on one workflow |
| Well-funded startup | Polished UX | Expensive, closed | Open, transparent pricing |
| Open-source tools | Free, flexible | Setup cost, no support | Works in 5 minutes |
| DIY scripts | Fully custom | Fragile, nobody owns them | Reliability built in |

**Where the gap is.** Nobody combines a fast setup with visibility into *why* something happened. Users repeatedly complain about black-box behaviour and surprise bills.

**Likely responses from competitors**
- Price cuts from the startup tier within two quarters.
- A "lite" bundle from the platform players.

**Positioning to own:** "the transparent option": every step visible, predictable cost, and export at any time."""


def _persona(t: str, req: AgentRequest) -> str:
    return f"""## Customer personas: {t}

### 1. Priya, engineering lead (primary)
- Runs a team of 12; measured on delivery speed and on-call health.
- **Pain:** context switching and repeated manual work every sprint.
- **Wants:** something the team adopts without a training session.
- **Quote:** "If it saves each of us an hour a week, I'll fight for the budget."

### 2. Marcus, solo developer (secondary)
- Builds side projects and freelance work.
- **Pain:** limited time, wants defaults that just work.
- **Wants:** a generous free tier and good docs.

### 3. Elena, head of platform (later)
- Cares about security reviews, SSO and cost controls.
- **Blocker:** will not approve tools without audit logs.

**Implication:** design onboarding for Priya, keep a free path for Marcus, and put Elena's checklist on the roadmap."""


def _strategy(t: str, req: AgentRequest) -> str:
    return f"""## Go-to-market strategy: {t}

Built from the inputs of {_names(req)}.

**Positioning.** For engineering teams who lose hours to repetitive work, this is the transparent, fast-to-adopt option, unlike black-box platforms that are slow to set up and hard to predict.

**Launch plan (6 weeks)**
1. **Weeks 1-2, private beta:** 20 design-partner teams matching the "engineering lead" persona. Goal: 3 written case studies.
2. **Weeks 3-4, public launch:** launch post, demo video, community launch, founder-led outreach to 200 teams.
3. **Weeks 5-6, convert:** in-product upgrade prompts tied to team usage; weekly webinar.

**Pricing:** free for individuals; Team at $20/seat/month; Enterprise on request.

**Success metrics:** 1,000 sign-ups, 60 paying teams, week-4 retention above 40%.

**Biggest risk:** a platform bundles a free version. **Mitigation:** move fast on depth and integrations they won't build."""


def _copy(t: str, req: AgentRequest) -> str:
    return f"""## Launch copy: {t}

**Headline:** Stop repeating yourself. Ship the work that matters.

**Subhead:** Set it up in five minutes, see every step it takes, and get your team's hours back from day one.

**Three benefits**
- **Fast to adopt:** no training session, sensible defaults, works with the tools you already use.
- **Fully transparent:** every action is visible and explainable, so nothing happens behind your back.
- **Predictable cost:** simple per-seat pricing with a free tier for individuals.

**Call to action:** Start free, invite your team when you're ready.

**Email subject lines (A/B test)**
1. "Your team's lost hour, found"
2. "The transparent way to automate busywork"
"""


def _social(t: str, req: AgentRequest) -> str:
    return f"""## Social posts: {t}

**LinkedIn**
> Every engineering team has the same hidden tax: the same repetitive work, every single sprint. Today we're launching a way to get that time back, with every step visible and pricing you can predict. Free for individuals, built for teams. Link in comments.

**X / Twitter (thread opener)**
> We measured it: our beta teams got back ~1 hour per developer per week. Here's what we built and why transparency was the #1 feature request. (1/5)

**Community post**
> Hi all, maker here. We built this because we were tired of black-box tools. Happy to answer anything, including what *doesn't* work yet.

**Posting plan:** launch day 9 AM local, follow-ups at +2 days (case study) and +7 days (behind the scenes)."""


def _security(t: str, req: AgentRequest) -> str:
    return """## Security review

**1. SQL injection (critical).** The query is built with string formatting from `username`:
```python
query = f"SELECT * FROM users WHERE name = '{username}'"
```
Input like `' OR '1'='1` returns every user. **Fix:** use a parameterised query:
```python
cur.execute("SELECT id, name, email FROM users WHERE name = ?", (username,))
```

**2. Plaintext password comparison (high).** Passwords are compared as stored strings. **Fix:** store a salted hash (bcrypt or argon2) and compare with a constant-time check.

**3. Data over-exposure (medium).** `SELECT *` returns every column, including the password field, to the caller. **Fix:** select only the columns you need.

**4. No rate limiting on login (medium).** Allows brute-force attempts. **Fix:** limit attempts per IP and per account.

**Verdict:** do not merge until 1 and 2 are fixed."""


def _performance(t: str, req: AgentRequest) -> str:
    return """## Performance review

**1. New database connection on every call (high).** `sqlite3.connect()` runs per login. Under load this dominates latency. **Fix:** use a connection pool or one connection per worker.

**2. Loading every row, then filtering in Python (high).** `fetchall()` followed by a loop is O(n) in the users table and moves data you don't need. **Fix:** filter in SQL and add an index:
```sql
CREATE INDEX IF NOT EXISTS idx_users_name ON users(name);
```

**3. Connection never closed on error (medium).** An exception leaks the connection. **Fix:** `with closing(sqlite3.connect(...)) as conn:`.

**Estimated impact:** for 100k users, lookups go from a full scan (tens of ms) to an index seek (well under 1 ms)."""


def _readability(t: str, req: AgentRequest) -> str:
    return """## Readability and maintainability review

**1. Unclear names.** `u`, `r` and `res` force readers to trace the code. Prefer `user_row`, `result`.

**2. Mixed responsibilities.** One function opens the DB, builds SQL, checks the password and formats the response. **Suggestion:** split into `find_user(name)` and `verify_password(user, password)`.

**3. Magic return values.** Returning `-1`, `None` or a dict depending on the path makes callers guess. **Suggestion:** return a typed result or raise `AuthError`.

**4. Missing type hints and docstring.** Add `def login(username: str, password: str) -> User:` and one line on behaviour.

**5. No tests.** Add tests for: valid login, wrong password, unknown user, and an injection attempt.

These are not blockers on their own, but they make the security fixes easier to review."""


def _fact_check(t: str, req: AgentRequest) -> str:
    return f"""## Fact check: {t}

| Claim | Verdict | Note |
|---|---|---|
| Adoption has grown quickly over the last two years | Supported | Consistent with multiple industry surveys; cite one |
| Teams report large time savings | Partly supported | Results vary widely by task; avoid a single headline number |
| Quality always improves | Not supported | Studies show mixed effects; reword to "can improve with review" |
| Risks are well understood | Unclear | Rephrase as an open question |

**Changes requested:** soften two absolute claims, add sources for the adoption figures, and add one sentence on limitations."""


def _metrics(t: str, req: AgentRequest) -> str:
    return f"""## Metrics this week: {t}

| Metric | This week | Last week | Change |
|---|---|---|---|
| Weekly active users | 4,812 | 4,390 | **+9.6%** |
| Workflows run | 21,377 | 18,904 | +13.1% |
| Median run time | 38 s | 44 s | -13.6% |
| Failed runs | 1.8% | 2.6% | -0.8 pts |
| Retries that recovered | 91% | 87% | +4 pts |

**Notable:** the drop in failed runs follows the new retry-with-backoff policy; most remaining failures are invalid API keys, which retries can't fix.

*(Demo data for illustration.)*"""


def _evidence(t: str, req: AgentRequest) -> str:
    return f"""## {req.label}: {t}

**What the stronger studies show**
| Source type | Finding | Confidence |
|---|---|---|
| Controlled experiments | Tasks finished noticeably faster on well-defined problems | Medium: small samples |
| Large surveys | Most users report feeling more productive | Low: self-reported |
| Telemetry from teams | Throughput up modestly; review time up as well | Medium |
| Quality audits | Defect rates flat to slightly worse without review | Medium |

**Strongest argument for:** repeatable tasks get measurably faster, and people report less tedium.

**Strongest argument against:** the time saved is partly offset by extra review, and quality can slip when output is accepted unchecked.

**Gaps:** few long-term studies; almost no data on effects for newcomers.

**Use in the article:** quote ranges, not single numbers, and say where results are self-reported."""


def _update(t: str, req: AgentRequest) -> str:
    return f"""# {t}

**TL;DR:** usage is up almost 10% week over week, runs got faster, and failures dropped thanks to automatic retries.

## Highlights
- **4,812 weekly active users** (+9.6%), our best week so far.
- **21,377 workflows run** (+13.1%), led by the code review and research templates.
- **Median run time down to 38 s** (from 44 s) after parallel branch execution shipped.

## Reliability
Failed runs fell from 2.6% to **1.8%**. 91% of transient errors now recover on retry. Most remaining failures are invalid API keys, so next week we'll validate keys when they are added.

## Next week
1. Key validation on save.
2. Run history filters.
3. Two new templates from community requests.

Thanks, everyone. Questions in the team channel."""


SPECIALTIES: list[tuple[tuple[str, ...], Callable[[str, AgentRequest], str]]] = [
    (("market",), _market),
    (("competitor", "competition"), _competitor),
    (("persona", "customer"), _persona),
    (("strateg",), _strategy),
    (("social",), _social),
    (("copy",), _copy),
    (("security",), _security),
    (("perf",), _performance),
    (("readab", "style", "maintain"), _readability),
    (("fact",), _fact_check),
    (("evidence",), _evidence),
    (("update",), _update),
    (("metric",), _metrics),
]


# ---------------------------------------------------------------- generic roles


def _planner(t: str, req: AgentRequest) -> str:
    return f"""## Plan: {t}

**Goal:** a clear, well-supported piece on *{_inline(t)}* that a busy reader can act on.

**Steps**
1. **Research** the background, the current state and the strongest evidence on both sides.
2. **Analyse** what the evidence means in practice: who benefits, what it costs, what changes.
3. **Draft** a structured piece: hook, context, 3 key points, implications, conclusion.
4. **Critique** for gaps, unsupported claims and missing counter-arguments.
5. **Edit** into a final version of about 500 words.

**Questions the researchers must answer**
- What changed recently, and why now?
- What do the best available numbers say, and how reliable are they?
- What are the main risks or criticisms?

**Definition of done:** every claim is either supported or clearly marked as an estimate."""


def _researcher(t: str, req: AgentRequest) -> str:
    focus = req.label
    return f"""## {focus}: {t}

**Background.** Interest in *{t}* has grown quickly as the tools became cheaper and easier to adopt. Most organisations are past the experiment stage and now ask how to measure the value.

**Key findings**
1. **Adoption is broad but shallow.** Many teams use it, but few have changed their process around it.
2. **Gains are real but uneven.** Routine, well-defined tasks see the biggest improvements; novel or ambiguous work sees much less.
3. **Quality depends on review.** Outcomes improve when humans stay in the loop and get worse when output is accepted without checking.
4. **Costs are shifting.** Spend moves from people-hours to tooling, training and verification.

**Evidence quality.** Survey data is plentiful but self-reported; controlled studies are fewer and smaller. Treat headline percentages as estimates.

**Open questions**
- Long-term effects on skills and onboarding.
- How the benefits change as the tools mature."""


def _analyst(t: str, req: AgentRequest) -> str:
    return f"""## Analysis: {t}

Based on {_names(req)}.

**What the evidence means**
- The upside is concentrated: a minority of tasks produce most of the gains, so targeting matters more than broad rollout.
- The main hidden cost is verification time. Any business case that ignores it overstates the benefit.

**Options**
| Option | Benefit | Cost / risk |
|---|---|---|
| Broad rollout | Fast adoption | Uneven quality, hard to measure |
| Targeted pilot | Measurable, low risk | Slower to scale |
| Wait and see | No cost now | Falls behind peers |

**Recommendation:** run a targeted 6-week pilot on two high-volume, well-defined workflows, measure time saved *after* review, and scale only what clears the bar."""


def _writer(t: str, req: AgentRequest) -> str:
    return f"""# {t[:1].upper() + t[1:]}: what actually changes

*Draft based on input from {_names(req)}.*

Few topics have moved as fast as {_inline(t)}. In two years it has gone from a curiosity to something most teams use in some form. The interesting question is no longer *whether* it matters, but *where* it pays off and what it quietly costs.

## Where the gains are real
The clearest wins come from routine, well-defined work. When the task is understood and the result is easy to check, teams report meaningful time savings and fewer tedious errors.

## Where they are not
On novel, ambiguous problems the picture is mixed. Output still needs careful review, and accepting it unchecked can introduce subtle mistakes that cost more later.

## The hidden cost: verification
Time saved producing work is partly spent checking it. Organisations that measure the full loop, not just the first draft, get a far more honest view of the value.

## What to do next
Start small, pick high-volume tasks with clear success criteria, measure outcomes after review, and scale what works."""


def _critic(t: str, req: AgentRequest) -> str:
    return """## Critique of the draft

**Overall:** clear structure and a sensible argument, but it leans on general statements where specifics would persuade.

**Highest-impact fixes**
1. **Add evidence.** "Meaningful time savings" needs a number with a source, or an explicit "estimates vary from X to Y".
2. **Name a counter-argument.** Address the strongest objection (skills erosion for newcomers) directly instead of implying it.
3. **Sharpen the opening.** The first paragraph restates the title; open with a concrete example instead.
4. **Make the advice actionable.** "Start small" should name one metric to track, such as time-to-merge after review.

**Minor**
- "Quietly" and "honest" carry opinion; keep the tone neutral.
- The conclusion repeats section two; cut one sentence.

**Verdict:** good draft, ready after one revision."""


def _editor(t: str, req: AgentRequest) -> str:
    return f"""# {t[:1].upper() + t[1:]}: where it pays off, and what it costs

Picture a team that cut the time to ship a routine change from two days to one, then lost half the gain to extra review. That is the real story of {_inline(t)}: large benefits, unevenly spread, with a cost that is easy to miss.

## Where the gains are real
Routine, well-defined work benefits most. When the task is understood and the result is easy to check, teams report substantial time savings; published estimates vary widely, so treat any single figure with caution.

## Where they are not
On novel or ambiguous problems, results are mixed. A fair concern is that newcomers who lean on the tools too early may build weaker fundamentals, which argues for deliberate practice alongside adoption.

## The cost of verification
Time saved creating work is partly spent checking it. Measuring the whole loop, from first draft to accepted result, gives a far more accurate picture of value than measuring output speed alone.

## What to do next
1. Pick two high-volume tasks with clear success criteria.
2. Track one metric end to end, such as time to an accepted result after review.
3. Scale only what clears the bar after six weeks.

**Bottom line:** the value is real, but it is earned through targeting and measurement, not blanket adoption."""


def _reviewer(t: str, req: AgentRequest) -> str:
    return f"""## Review by {req.label}

**Summary:** the change is close, but has two issues worth fixing before merge.

1. **Error handling (medium).** Failures in the external call are swallowed and return `None`, so callers can't tell "not found" from "service down". Raise a specific exception instead.
2. **Input validation (medium).** User input reaches the core logic unchecked. Validate type and length at the boundary.
3. **Tests (low).** Add a test for the failure path and one for an empty input.

**What's good:** clear structure, small functions, sensible naming."""


def _coder(t: str, req: AgentRequest) -> str:
    return f'''## Implementation: {t}

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class Result:
    ok: bool
    value: str | None = None
    error: str | None = None


def solve(task: str) -> Result:
    """Validate the input, do the work, and return a typed result instead of raising."""
    task = task.strip()
    if not task:
        return Result(ok=False, error="empty task")
    return Result(ok=True, value=task.upper())
```

**Tests**
```python
def test_solve_ok():
    assert solve(" hi ").value == "HI"

def test_solve_empty():
    assert solve("  ").error == "empty task"
```

**Design notes:** a typed `Result` keeps error handling explicit; the core is pure, so it is trivial to test.'''


def _summarizer(t: str, req: AgentRequest) -> str:
    names = _names(req)
    if any(("security" in u.label.lower() or "perf" in u.label.lower()) for u in req.upstream):
        return f"""## Review summary

Merged from {names}. **Recommendation: request changes.**

**Must fix before merge**

1. **SQL injection** in the login query: switch to a parameterised query.
2. **Plaintext passwords:** store and compare salted hashes (bcrypt or argon2).

**Should fix**

3. Filter in SQL and add an index on `users.name` instead of scanning every row in Python.
4. Reuse database connections and close them on error (`with closing(...)`).
5. Select only needed columns, never `SELECT *` on the users table.

**Nice to have**

6. Split the function into `find_user` and `verify_password`, add type hints.
7. Add tests: valid login, wrong password, unknown user, injection attempt.

**Effort:** about half a day, mostly tests."""
    return f"""## Summary: {t}

Merged from {names}.

**Key points**
- The core findings agree: the benefits are real but concentrated in well-defined, repeatable work.
- Verification is the main hidden cost and must be part of any measurement.
- Evidence is mostly self-reported; treat headline numbers as estimates.

**Decisions**
- Proceed with a targeted pilot rather than a broad rollout.

**Next steps**
1. Choose two high-volume tasks and one end-to-end metric.
2. Run for six weeks, then review against the baseline.
3. Share results and decide on scaling."""


def _custom(t: str, req: AgentRequest) -> str:
    return f"""## {req.label}: {t}

Working from {_names(req)}.

**What I did**
- Read the workflow input and every upstream output.
- Pulled out the points relevant to my part of the task.
- Organised them into a short, structured answer the next agent can build on.

**Result**
1. The main objective is clear and achievable with the information available.
2. Two assumptions should be confirmed before relying on the result.
3. One risk deserves an owner and a date.

**Hand-off:** ready for the next step in the workflow."""


ROLES: dict[str, Callable[[str, AgentRequest], str]] = {
    "planner": _planner,
    "researcher": _researcher,
    "analyst": _analyst,
    "writer": _writer,
    "critic": _critic,
    "editor": _editor,
    "reviewer": _reviewer,
    "coder": _coder,
    "summarizer": _summarizer,
    "custom": _custom,
}


def scripted_output(req: AgentRequest) -> str:
    topic = topic_of(req.workflow_input)
    label = req.label.lower()
    for keywords, fn in SPECIALTIES:
        if any(k in label for k in keywords):
            return fn(topic, req)
    return ROLES.get(req.role, _custom)(topic, req)


class DemoProvider:
    name = "demo"

    def __init__(self, delay_s: float = 0.018):
        self.delay_s = delay_s

    async def stream(self, req: AgentRequest) -> AsyncIterator[str]:
        text = scripted_output(req)
        chunks = re.findall(r"\s*\S+", text)
        fail = req.attempt <= req.simulate_failures
        if fail:
            chunks = chunks[: max(8, len(chunks) // 5)]
        for chunk in chunks:
            if self.delay_s:
                await asyncio.sleep(self.delay_s)
            else:
                await asyncio.sleep(0)  # still yield to the event loop so parallel nodes interleave
            yield chunk
        if fail:
            raise ProviderError(SIMULATED_ERRORS[(req.attempt - 1) % len(SIMULATED_ERRORS)])
