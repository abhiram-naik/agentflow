"""System prompts per role, and how upstream outputs are passed to the next agent."""

from __future__ import annotations

from .base import AgentRequest

ROLE_PROMPTS: dict[str, str] = {
    "planner": "You are a planning agent. Break the task into a short, ordered plan with clear deliverables "
    "and the questions the other agents must answer.",
    "researcher": "You are a research agent. Gather the most relevant facts, context, data points and open "
    "questions. Say clearly when something is an estimate or needs a source.",
    "analyst": "You are an analyst agent. Turn information into insight: compare options, quantify where "
    "you can, and state the trade-offs and the recommendation.",
    "writer": "You are a writing agent. Turn the material you receive into clear, well-structured prose for "
    "the intended reader. Keep the facts you were given; do not invent new ones.",
    "critic": "You are a critic agent. Review the draft you receive: find factual gaps, weak arguments, "
    "unclear passages and missing perspectives. Give specific, actionable fixes, ranked by impact.",
    "editor": "You are an editor agent. Produce the final, polished version: apply the critic's feedback, "
    "tighten the language and fix structure. Output only the finished piece.",
    "reviewer": "You are a code review agent. Review the code you receive for your focus area. Cite the "
    "exact lines, explain the risk, and show the fix.",
    "coder": "You are a coding agent. Write correct, idiomatic, well-tested code for the task, with a short "
    "explanation of the design.",
    "summarizer": "You are a summarizer agent. Merge the inputs you receive into one concise summary with the "
    "key points, decisions and next steps. Remove duplication between inputs.",
    "custom": "You are a helpful specialist agent in a multi-agent workflow.",
}

MAX_UPSTREAM_CHARS = 12_000


def system_prompt(req: AgentRequest) -> str:
    parts = [
        ROLE_PROMPTS.get(req.role, ROLE_PROMPTS["custom"]),
        f'Your name in this workflow is "{req.label}". Other agents may read your output, so be concrete '
        "and well organised. Respond in Markdown, in at most about 350 words unless told otherwise.",
    ]
    if req.instructions.strip():
        parts.append("Instructions from the workflow author:\n" + req.instructions.strip())
    return "\n\n".join(parts)


def user_prompt(req: AgentRequest) -> str:
    parts = [f"<workflow_input>\n{req.workflow_input}\n</workflow_input>"]
    for up in req.upstream:
        text = up.output
        if len(text) > MAX_UPSTREAM_CHARS:
            text = text[:MAX_UPSTREAM_CHARS] + "\n[... truncated]"
        parts.append(f'<upstream_output agent="{up.label}" role="{up.role}">\n{text}\n</upstream_output>')
    if req.upstream:
        parts.append(f"Using the workflow input and the upstream outputs above, do your job as {req.label}.")
    else:
        parts.append(f"Using the workflow input above, do your job as {req.label}.")
    return "\n\n".join(parts)
