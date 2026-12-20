"""Этап 2. Дедупликация по complaint_id."""
from __future__ import annotations

from ..domain.complaint import COLUMNS, ValidComplaint, fingerprint
from ..domain.model import Decision, Related
from ..domain.reasons import Code, Finding
from ..domain.rows import RawRow
from .earlier import Earlier


def check(complaint: ValidComplaint, earlier: Earlier) -> Decision | ValidComplaint:
    """Ранее была строка с тем же complaint_id: полная копия → DUPLICATE_MESSAGE, иначе → COMPLAINT_ID_CONFLICT."""
    if complaint.complaint_id not in earlier.by_complaint_id:
        return complaint

    first = earlier.by_complaint_id[complaint.complaint_id]
    differing = differing_fields(first.source, complaint.source)
    finding = (Finding.of(Code.COMPLAINT_ID_CONFLICT, row=first.source.row, fields=", ".join(differing))
               if differing else
               Finding.of(Code.DUPLICATE_MESSAGE, complaint_id=complaint.complaint_id, row=first.source.row))
    return Decision(complaint.source, (finding,), links=first.links, related=Related.to(first.source))


def differing_fields(a: RawRow, b: RawRow) -> list[str]:
    fa, fb = fingerprint(a), fingerprint(b)
    return [col for col in COLUMNS if fa[col] != fb[col]]
