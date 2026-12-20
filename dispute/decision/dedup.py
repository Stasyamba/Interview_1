"""Этап 2. Дедупликация по complaint_id."""
from __future__ import annotations

from typing import TYPE_CHECKING

from ..domain.model import COMPLAINT_COLUMNS, Complaint, Decision
from ..domain.reasons import Code

if TYPE_CHECKING:
    from .processor import History


def reject_copy(complaint: Complaint, decision: Decision, history: History) -> bool:
    """Ранее была строка с тем же complaint_id: полная копия → DUPLICATE_MESSAGE, иначе → COMPLAINT_ID_CONFLICT."""
    first = history.first_with_complaint_id(complaint.complaint_id)
    if first is None:
        return False

    decision.related = first.complaint
    decision.links = list(first.links)
    differing = differing_fields(first.complaint, complaint)
    if differing:
        decision.add(Code.COMPLAINT_ID_CONFLICT, row=first.complaint.row, fields=", ".join(differing))
    else:
        decision.add(Code.DUPLICATE_MESSAGE, complaint_id=first.complaint.complaint_id, row=first.complaint.row)
    return True


def differing_fields(a: Complaint, b: Complaint) -> list[str]:
    fa, fb = a.fingerprint(), b.fingerprint()
    return [col for col in COMPLAINT_COLUMNS if fa[col] != fb[col]]
