"""Built-in example workflows shown in the UI's template gallery."""

from __future__ import annotations

from typing import Any

from .models import WorkflowSpec

COL = 255  # horizontal spacing used for the hand-placed layouts below


def _n(
    node_id: str,
    label: str,
    x: int,
    y: int,
    kind: str = "agent",
    role: str = "custom",
    instructions: str = "",
    **config: Any,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "kind": kind,
        "label": label,
        "position": {"x": x * COL, "y": y},
        "config": {"role": role, "instructions": instructions, **config},
    }


def _e(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    return [{"source": s, "target": t} for s, t in pairs]


TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "research-report",
        "name": "Research report",
        "tagline": "Plan, research in parallel, write, critique, edit",
        "icon": "doc",
        "default_input": "The impact of AI coding assistants on software engineering productivity",
        "spec": {
            "name": "Research report",
            "description": "A planner splits the topic, two researchers work in parallel, then a writer, "
            "a critic and an editor turn the findings into a polished article.",
            "nodes": [
                _n("input", "Topic", 0, 200, kind="input"),
                _n("planner", "Planner", 1, 200, role="planner"),
                _n(
                    "res_bg",
                    "Background Researcher",
                    2,
                    90,
                    role="researcher",
                    instructions="Focus on history, context and the current state.",
                ),
                _n(
                    "res_data",
                    "Evidence Researcher",
                    2,
                    310,
                    role="researcher",
                    instructions="Focus on data, studies and the strongest evidence on both sides.",
                ),
                _n("writer", "Writer", 3, 200, role="writer"),
                _n("critic", "Critic", 4, 200, role="critic"),
                _n("editor", "Editor", 5, 200, role="editor"),
                _n("output", "Final article", 6, 200, kind="output"),
            ],
            "edges": _e(
                ("input", "planner"),
                ("planner", "res_bg"),
                ("planner", "res_data"),
                ("res_bg", "writer"),
                ("res_data", "writer"),
                ("writer", "critic"),
                ("critic", "editor"),
                ("writer", "editor"),
                ("editor", "output"),
            ),
        },
    },
    {
        "id": "product-launch",
        "name": "Product launch kit",
        "tagline": "Three analysts in parallel feed a strategist and two copywriters",
        "icon": "rocket",
        "default_input": "A developer tool that turns repetitive engineering chores into one-click workflows",
        "spec": {
            "name": "Product launch kit",
            "description": "Market, competitor and customer analysis run at the same time, a strategist "
            "combines them, then launch copy and social posts are written in parallel.",
            "nodes": [
                _n("input", "Product idea", 0, 200, kind="input"),
                _n("market", "Market Analyst", 1, 40, role="analyst"),
                _n("competitor", "Competitor Analyst", 1, 200, role="analyst"),
                _n("persona", "Customer Persona Researcher", 1, 360, role="researcher"),
                _n(
                    "strategy",
                    "Strategist",
                    2,
                    200,
                    role="analyst",
                    instructions="Combine all three analyses into one go-to-market plan.",
                ),
                _n("copy", "Copywriter", 3, 110, role="writer"),
                _n("social", "Social Media Writer", 3, 290, role="writer"),
                _n("output", "Launch kit", 4, 200, kind="output"),
            ],
            "edges": _e(
                ("input", "market"),
                ("input", "competitor"),
                ("input", "persona"),
                ("market", "strategy"),
                ("competitor", "strategy"),
                ("persona", "strategy"),
                ("strategy", "copy"),
                ("strategy", "social"),
                ("copy", "output"),
                ("social", "output"),
            ),
        },
    },
    {
        "id": "code-review",
        "name": "Code review panel",
        "tagline": "Security, performance and readability reviewers, then one verdict",
        "icon": "code",
        "default_input": (
            "import sqlite3\n\n"
            "def login(username, password):\n"
            "    conn = sqlite3.connect('app.db')\n"
            "    query = f\"SELECT * FROM users WHERE name = '{username}'\"\n"
            "    r = conn.execute(query).fetchall()\n"
            "    for u in r:\n"
            "        if u[2] == password:\n"
            "            return {'ok': True, 'user': u}\n"
            "    return -1\n"
        ),
        "spec": {
            "name": "Code review panel",
            "description": "Three specialist reviewers read the same code in parallel; a lead reviewer "
            "merges their findings into one prioritised verdict.",
            "nodes": [
                _n("input", "Code", 0, 200, kind="input"),
                _n(
                    "security",
                    "Security Reviewer",
                    1,
                    40,
                    role="reviewer",
                    instructions="Focus only on security: injection, auth, secrets, data exposure.",
                ),
                _n(
                    "perf",
                    "Performance Reviewer",
                    1,
                    200,
                    role="reviewer",
                    instructions="Focus only on performance and resource handling.",
                ),
                _n(
                    "readability",
                    "Readability Reviewer",
                    1,
                    360,
                    role="reviewer",
                    instructions="Focus only on readability, structure, naming and tests.",
                ),
                _n(
                    "lead",
                    "Lead Reviewer",
                    2,
                    200,
                    role="summarizer",
                    instructions="Merge the three reviews into one verdict with must-fix, should-fix "
                    "and nice-to-have items.",
                ),
                _n("output", "Verdict", 3, 200, kind="output"),
            ],
            "edges": _e(
                ("input", "security"),
                ("input", "perf"),
                ("input", "readability"),
                ("security", "lead"),
                ("perf", "lead"),
                ("readability", "lead"),
                ("lead", "output"),
            ),
        },
    },
    {
        "id": "resilience-demo",
        "name": "Retries and failures",
        "tagline": "Watch a flaky agent recover, and a failing branch get isolated",
        "icon": "shield",
        "default_input": "Weekly product update for the AgentFlow team",
        "spec": {
            "name": "Retries and failures",
            "description": "Metrics Collector fails once and recovers on retry. Changelog Scraper keeps "
            "failing, so only its branch is skipped while the rest of the workflow finishes.",
            "nodes": [
                _n("input", "Brief", 0, 200, kind="input"),
                _n(
                    "metrics",
                    "Metrics Collector",
                    1,
                    90,
                    role="researcher",
                    simulate_failures=1,
                    max_retries=2,
                    timeout_s=30,
                ),
                _n(
                    "changelog",
                    "Changelog Scraper",
                    1,
                    310,
                    role="researcher",
                    simulate_failures=5,
                    max_retries=2,
                    timeout_s=30,
                ),
                _n("writer", "Update Writer", 2, 90, role="writer"),
                _n("digest", "Changelog Digest", 2, 310, role="summarizer"),
                _n("out_update", "Weekly update", 3, 90, kind="output"),
                _n("out_digest", "Changelog", 3, 310, kind="output"),
            ],
            "edges": _e(
                ("input", "metrics"),
                ("input", "changelog"),
                ("metrics", "writer"),
                ("changelog", "digest"),
                ("writer", "out_update"),
                ("digest", "out_digest"),
            ),
        },
    },
]


def list_templates() -> list[dict[str, Any]]:
    # Round-trip through the model so defaults are filled in and the templates are always valid.
    return [{**t, "spec": WorkflowSpec.model_validate(t["spec"]).model_dump()} for t in TEMPLATES]
