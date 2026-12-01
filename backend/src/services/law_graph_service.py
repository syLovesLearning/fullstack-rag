"""004/005 法条→案例关联图谱聚合服务（纯内存聚合 + 完整法条原文切片反查）。"""

from typing import Any
from uuid import UUID

from src.infra.law_linker import extract_substantive_articles, is_law_doc
from src.schemas.law_graph import CaseNode, FavorStats, LawCaseEdge, LawGraphResponse, LawNode


def _collect_doc_texts(doc: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
    detail = doc.get("case_detail") if isinstance(doc.get("case_detail"), dict) else {}
    raw_items = detail.get("claim_items") if isinstance(detail.get("claim_items"), list) else []
    claim_items = [it for it in raw_items if isinstance(it, dict)]

    texts: list[str] = []
    for it in claim_items:
        cit = str(it.get("citation") or "").strip()
        if cit:
            texts.append(cit)
    for out in doc.get("outcomes") or []:
        if str(out).strip():
            texts.append(str(out).strip())
    for clm in doc.get("claims") or []:
        if str(clm).strip():
            texts.append(str(clm).strip())
    reason = str(doc.get("favor_reason") or "").strip()
    if reason:
        texts.append(reason)
    return texts, claim_items


def _is_candidate_case(doc: dict[str, Any], claim_items: list[dict[str, Any]]) -> bool:
    if doc.get("status") != "READY":
        return False
    fname = str(doc.get("file_name") or "")
    if is_law_doc(fname):
        return False
    favor = str(doc.get("favor_party") or "unknown")
    return bool(claim_items or doc.get("claims") or doc.get("outcomes") or favor != "unknown")


class LawGraphService:
    def __init__(self, repo: Any) -> None:
        self._repo = repo

    async def _lookup_law_text(
        self, law_name: str, cn_art: str, num_art: str
    ) -> tuple[str, str, int | None]:
        finder = getattr(self._repo, "find_law_full_text", None)
        if not callable(finder):
            return "", "", None
        try:
            hit = await finder(law_name, cn_art, num_art)
        except Exception:
            return "", "", None
        if not isinstance(hit, dict):
            return "", "", None
        content = str(hit.get("content") or "").strip()[:1200]
        source_file = str(hit.get("file_name") or "")
        chunk_idx = hit.get("chunk_index")
        return content, source_file, int(chunk_idx) if isinstance(chunk_idx, int) else None

    async def build_graph(self, limit_laws: int = 12, limit_cases: int = 20) -> LawGraphResponse:
        docs = await self._repo.list_documents()
        law_meta: dict[str, tuple[str, str, str, str]] = {}
        law_doc_ids: dict[str, list[UUID]] = {}
        edge_citations: dict[tuple[str, UUID], list[str]] = {}
        case_payloads: dict[UUID, dict[str, Any]] = {}

        for doc in docs:
            texts, claim_items = _collect_doc_texts(doc)
            if not _is_candidate_case(doc, claim_items):
                continue
            anchors = extract_substantive_articles(texts, limit=20)
            if not anchors:
                continue

            doc_id: UUID = doc["id"]
            favor = str(doc.get("favor_party") or "unknown")
            if favor not in ("employee", "employer", "partial", "unknown"):
                favor = "unknown"

            case_payloads[doc_id] = {
                "doc_id": doc_id,
                "file_name": str(doc.get("file_name") or ""),
                "favor_party": favor,
                "favor_reason": str(doc.get("favor_reason") or ""),
                "claims": [str(x) for x in (doc.get("claims") or [])],
                "outcomes": [str(x) for x in (doc.get("outcomes") or [])],
                "claim_items": claim_items,
            }

            for law_name, cn_art, num_art in anchors:
                law_id = f"{law_name}:{cn_art}"
                label = f"《{law_name}》{cn_art}"
                law_meta[law_id] = (law_name, cn_art, num_art, label)
                doc_list = law_doc_ids.setdefault(law_id, [])
                if doc_id not in doc_list:
                    doc_list.append(doc_id)
                cits = edge_citations.setdefault((law_id, doc_id), [])
                if label not in cits:
                    cits.append(label)

        sorted_law_ids = sorted(
            law_doc_ids.keys(),
            key=lambda lid: (-len(law_doc_ids[lid]), law_meta[lid][0], law_meta[lid][1]),
        )[:limit_laws]

        laws: list[LawNode] = []
        edges: list[LawCaseEdge] = []
        doc_linked_laws: dict[UUID, list[str]] = {}

        for lid in sorted_law_ids:
            all_dids = law_doc_ids[lid]
            stats = FavorStats()
            for did in all_dids:
                fp = case_payloads[did]["favor_party"]
                setattr(stats, fp, getattr(stats, fp) + 1)

            law_name, cn_art, num_art, label = law_meta[lid]
            full_text, source_file, source_chunk_idx = await self._lookup_law_text(law_name, cn_art, num_art)
            laws.append(
                LawNode(
                    law_id=lid,
                    law_name=law_name,
                    article=cn_art,
                    label=label,
                    case_count=len(all_dids),
                    favor_stats=stats,
                    full_text=full_text,
                    source_file=source_file,
                    source_chunk_index=source_chunk_idx,
                )
            )
            for did in all_dids[:limit_cases]:
                doc_linked_laws.setdefault(did, []).append(lid)
                edges.append(
                    LawCaseEdge(
                        law_id=lid,
                        doc_id=did,
                        citations=edge_citations.get((lid, did), [label]),
                    )
                )

        cases = [
            CaseNode(**case_payloads[did], linked_law_ids=linked_ids)
            for did, linked_ids in doc_linked_laws.items()
        ]
        return LawGraphResponse(laws=laws, cases=cases, edges=edges)
