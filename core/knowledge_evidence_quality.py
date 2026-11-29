"""M680: evidence-quality summary for one Knowledge Assistant answer (descriptive, deterministic, read-only).

The assistant already shows, per passage, the review status, OCR and the term coverage. What it did not say is
how WEAK the evidence of the answer is as a whole. This module lists explicit, countable facts about the evidence
items of one answer - it does not grade truth, does not re-rank, and changes neither the answer nor the evidence.

Per passage (``flags``)
* ``OCR_TEXT``            - the page text came from OCR (``method == "ocr"``): characters and digits may be misread;
* ``UNREVIEWED_EXTRACT``  - the page text is as extracted (``review_status == "extracted"``), not reviewed;
* ``EDITED_TEXT``         - the page text was edited after extraction (``review_status == "edited"``);
* ``INSTRUCTION_LIKE``    - the passage or its page holds instruction-like text (treated as data only);
* ``PARTIAL_TERM_MATCH``  - the passage covers less than ``PARTIAL_COVERAGE`` of the IDF-weighted question terms
                            (a display threshold of this summary, not a validated cut-off);
* ``IN_CONFLICT``         - the passage holds one side of a detected numeric conflict.

Per answer (``answer_flags``)
* ``NO_EVIDENCE``         - no passage;
* ``SINGLE_DOCUMENT``     - every passage comes from one document (no independent corroboration);
* ``ALL_OCR`` / ``NONE_REVIEWED`` - every passage is OCR text / none is from an approved (reviewed) page;
* ``CONFLICTS``           - the retrieval detected conflicting values.

``level`` is ``NO_EVIDENCE``, ``WEAK`` (any answer flag except CONFLICTS, or every passage carries a flag),
``MIXED`` (some passages carry a flag, or CONFLICTS) or ``NO_FLAG_RAISED``. ``NO_FLAG_RAISED`` means none of these
checks fired; it is NOT a statement that the answer is correct (the citation checks are not semantic verification).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List

QUALITY_VERSION = "M680 KA evidence quality v1"
PARTIAL_COVERAGE = 0.5
NO_EVIDENCE, WEAK, MIXED, NO_FLAG_RAISED = "NO_EVIDENCE", "WEAK", "MIXED", "NO_FLAG_RAISED"
FLAG_TEXT = {
    "OCR_TEXT": "OCR text", "UNREVIEWED_EXTRACT": "unreviewed extract", "EDITED_TEXT": "edited text",
    "INSTRUCTION_LIKE": "instruction-like text", "PARTIAL_TERM_MATCH": "partial term match",
    "IN_CONFLICT": "in a value conflict",
    "NO_EVIDENCE": "no passage", "SINGLE_DOCUMENT": "single document", "ALL_OCR": "all passages are OCR text",
    "NONE_REVIEWED": "no passage from a reviewed page", "CONFLICTS": "conflicting values detected",
}
NOT_CORRECTNESS = "Evidence-quality flags describe the sources; they do not verify the answer."


def _conflict_ids(conflicts: Iterable[Any]) -> set:
    ids = set()
    for conflict in conflicts or ():
        for _value, chunk_id in getattr(conflict, "values", ()) or ():
            ids.add(str(chunk_id))
    return ids


def passage_flags(item: Any, conflict_ids: set) -> List[str]:
    flags = []
    if getattr(item, "method", "") == "ocr":
        flags.append("OCR_TEXT")
    status = getattr(item, "review_status", "")
    if status == "extracted":
        flags.append("UNREVIEWED_EXTRACT")
    elif status == "edited":
        flags.append("EDITED_TEXT")
    if getattr(item, "instruction_like", False) or getattr(item, "page_instruction_like", False):
        flags.append("INSTRUCTION_LIKE")
    coverage = getattr(item, "coverage", None)
    if isinstance(coverage, (int, float)) and coverage < PARTIAL_COVERAGE:
        flags.append("PARTIAL_TERM_MATCH")
    if f"p{getattr(item, 'page_id', '')}:{getattr(item, 'start', '')}-{getattr(item, 'end', '')}" in conflict_ids:
        flags.append("IN_CONFLICT")
    return flags


def assess(answer: Any) -> Dict[str, Any]:
    """The summary for ``answer`` (``core.knowledge_answer.Answer``-like: ``evidence`` and ``retrieval``)."""
    evidence = list(getattr(answer, "evidence", None) or [])
    retrieval = getattr(answer, "retrieval", None)
    conflicts = list(getattr(retrieval, "conflicts", None) or []) if retrieval is not None else []
    ids = _conflict_ids(conflicts)
    passages = [{"label": getattr(e, "label", ""), "document_id": getattr(e, "document_id", None),
                 "flags": passage_flags(e, ids)} for e in evidence]
    answer_flags: List[str] = []
    if not evidence:
        answer_flags.append("NO_EVIDENCE")
    else:
        if len({p["document_id"] for p in passages}) == 1:
            answer_flags.append("SINGLE_DOCUMENT")
        if all(getattr(e, "method", "") == "ocr" for e in evidence):
            answer_flags.append("ALL_OCR")
        if not any(getattr(e, "review_status", "") == "approved" for e in evidence):
            answer_flags.append("NONE_REVIEWED")
    if conflicts:
        answer_flags.append("CONFLICTS")
    flagged = sum(1 for p in passages if p["flags"])
    if not evidence:
        level = NO_EVIDENCE
    elif any(f != "CONFLICTS" for f in answer_flags) or flagged == len(passages):
        level = WEAK
    elif flagged or conflicts:
        level = MIXED
    else:
        level = NO_FLAG_RAISED
    return {"version": QUALITY_VERSION, "level": level, "answer_flags": answer_flags, "passages": passages,
            "documents": len({p["document_id"] for p in passages}), "flagged_passages": flagged,
            "note": NOT_CORRECTNESS}


def summary_text(quality: Dict[str, Any]) -> str:
    parts = [f"{quality['level']}"]
    if quality["answer_flags"]:
        parts.append(", ".join(FLAG_TEXT[f] for f in quality["answer_flags"]))
    if quality["passages"]:
        parts.append(f"{quality['documents']} document(s), {quality['flagged_passages']} of "
                     f"{len(quality['passages'])} passage(s) flagged")
        detail = "; ".join(f"{p['label']}: {', '.join(FLAG_TEXT[f] for f in p['flags'])}"
                           for p in quality["passages"] if p["flags"])
        if detail:
            parts.append(detail)
    return " - ".join(parts) + ". " + quality["note"]
