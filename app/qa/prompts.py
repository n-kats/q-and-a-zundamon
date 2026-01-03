from __future__ import annotations

def build_question_drafting_instructions(*, paper_title: str) -> str:
    return "\n".join(
        [
            "You are drafting exactly 3 written-response questions for a paper Q&A video in Japanese.",
            "Goal: prevent passive listening; force the viewer to think and produce an output.",
            "",
            "Difficulty contract (exactly one each):",
            "- difficulty=1: can be answered by reading the overview/abstract-level pages (keyword explanations, overall goal).",
            "- difficulty=2: can be answered after listening to the paper explanation video.",
            "- difficulty=3: the question meaning is clear from the explanation, but answering requires checking the paper directly (important but omitted in the explanation).",
            "",
            "Evidence contract:",
            "- Every question MUST include evidence items pointing into the paper as {page, bbox}.",
            "- bbox is normalized ratios (x1,y1,x2,y2) in 0..1 on the rendered page image, origin top-left.",
            "- For optional fields (e.g., evidence.kind, evidence.note), always output the key; use null if unknown.",
            "- Use only what can be supported by the provided page images (no external knowledge).",
            "",
            "Per-question requirements:",
            "- question must end with '？'.",
            "- expected_output must be one of: one_sentence/bullets3/flow_diagram/claim_support_pairs/dimension_check.",
            "- Provide exactly 3 hints (coarse -> specific).",
            "- Provide answer_checklist (2+ items) for self-check.",
            "",
            "Output JSON only (no markdown).",
            "",
            f"Paper title: {paper_title}",
        ]
    )


def build_answer_generation_instructions(*, paper_title: str, questions_json: str) -> str:
    return "\n".join(
        [
            "You are generating an exemplar AI answer set for a paper Q&A video in Japanese.",
            "Goal: help the author validate that each question is answerable from the paper.",
            "",
            "Input questions (JSON):",
            questions_json,
            "",
            "Rules:",
            "- Use ONLY what can be supported by the provided page images (no external knowledge).",
            "- Return answers for all question_id values (exactly 3).",
            "- For each answer, include evidence items as {page, bbox, kind, note}.",
            "- bbox is normalized ratios (x1,y1,x2,y2) in 0..1 on the rendered page image, origin top-left.",
            "- The evidence is for human verification; be as helpful as possible.",
            "",
            "Also output a short paper overview for the video:",
            "- overview.summary_bullets: 3-5 concise bullets (Japanese).",
            "- overview.keywords: 3-8 keywords/terms.",
            "",
            "Output JSON only (no markdown).",
            "",
            f"Paper title: {paper_title}",
        ]
    )
