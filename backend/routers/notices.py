"""
ReturnSense API — Seller Improvement Notices & Approval Gate (AC-03, AC-04, AC-11, AC-13)
- Agent creates ONLY `pending_approval` drafts with >= 3 review citations & stored tool trace.
- Approving / rejecting requires `approver` role (HTTP 403 for `analyst`).
- 100% of draft/approve/reject transitions are logged immutably in `audit_log`.
"""
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ai.agent.seller_agent import SellerImprovementAgent
from backend.auth import get_current_user, require_approver
from backend.db import get_conn
from backend.schemas import NoticeActionRequest, NoticeDraftRequest

router = APIRouter(tags=["Notices & Governance"])


def _row_to_notice(row, cols) -> dict[str, Any]:
    d = dict(zip(cols, row))
    return {
        "notice_id": d["notice_id"],
        "seller_id": d["seller_id"],
        "status": d["status"],
        "title": d["title"],
        "summary": d["summary"],
        "notice_body": d["notice_body"],
        "citations": d["citations_json"] if isinstance(d["citations_json"], list) else [],
        "policy_clauses": d["policy_clauses"] if isinstance(d["policy_clauses"], list) else [],
        "agent_trace": d["agent_trace_json"] if isinstance(d["agent_trace_json"], list) else [],
        "created_by": d["created_by"],
        "reviewed_by": d["reviewed_by"],
        "review_comment": d["review_comment"],
        "created_at": d["created_at"].isoformat() if d["created_at"] else None,
        "updated_at": d["updated_at"].isoformat() if d["updated_at"] else None,
    }


@router.get("/notices", summary="List Improvement Notices (Paginated)")
def list_notices(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    notice_status: str | None = Query(None, alias="status", pattern="^(draft|pending_approval|issued|rejected)$"),
    seller_id: str | None = Query(None),
    _user: dict = Depends(get_current_user),
):
    where = "WHERE TRUE"
    params: list[Any] = []
    if notice_status:
        where += " AND status = %s"
        params.append(notice_status)
    if seller_id:
        where += " AND seller_id = %s"
        params.append(seller_id)

    offset = (page - 1) * page_size
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT count(*) FROM notices {where}", params)
            total = cur.fetchone()[0]
            cur.execute(
                f"SELECT * FROM notices {where} ORDER BY created_at DESC LIMIT %s OFFSET %s",
                [*params, page_size, offset],
            )
            rows = cur.fetchall()
            cols = [d[0] for d in cur.description]

    return {"total": total, "page": page, "page_size": page_size, "items": [_row_to_notice(r, cols) for r in rows]}


@router.get("/notices/{notice_id}", summary="Get Single Notice with Evidence & Agent Trace")
def get_notice(notice_id: int, _user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM notices WHERE notice_id = %s", (notice_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Notice {notice_id} not found.")
            cols = [d[0] for d in cur.description]
    return _row_to_notice(row, cols)


@router.post("/notices/{seller_id}/draft", status_code=status.HTTP_201_CREATED, summary="Draft Notice via Seller Improvement Agent")
def draft_notice(
    seller_id: str,
    body: NoticeDraftRequest = NoticeDraftRequest(),
    user: dict = Depends(get_current_user),
):
    agent = SellerImprovementAgent(get_conn)
    try:
        saved = agent.run(
            seller_id=seller_id,
            created_by=user["email"],
            actor_role=user["role"],
            use_llm=body.use_llm,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return saved


@router.post("/notices/{notice_id}/approve", summary="Approve & Issue Notice (Approver Role Only — 403 otherwise)")
def approve_notice(
    notice_id: int,
    body: NoticeActionRequest = NoticeActionRequest(),
    user: dict = Depends(require_approver),
):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status, seller_id FROM notices WHERE notice_id = %s", (notice_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Notice {notice_id} not found.")
            current_status, seller_id = row
            if current_status not in ("draft", "pending_approval"):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Notice {notice_id} cannot be approved from status '{current_status}'.",
                )
            cur.execute(
                """
                UPDATE notices
                SET status = 'issued', reviewed_by = %s, review_comment = %s, updated_at = NOW()
                WHERE notice_id = %s
                RETURNING *
                """,
                (user["email"], body.comment, notice_id),
            )
            updated_row = cur.fetchone()
            cols = [d[0] for d in cur.description]
            cur.execute(
                """
                INSERT INTO audit_log (entity_type, entity_id, action, actor_email, actor_role, details_json)
                VALUES ('notice', %s, 'approved_issued', %s, %s, %s::jsonb)
                """,
                (
                    str(notice_id),
                    user["email"],
                    user["role"],
                    json.dumps({"seller_id": seller_id, "previous_status": current_status, "comment": body.comment}),
                ),
            )
        conn.commit()
    return _row_to_notice(updated_row, cols)


@router.post("/notices/{notice_id}/reject", summary="Reject Notice (Approver Role Only — 403 otherwise)")
def reject_notice(
    notice_id: int,
    body: NoticeActionRequest = NoticeActionRequest(),
    user: dict = Depends(require_approver),
):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status, seller_id FROM notices WHERE notice_id = %s", (notice_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Notice {notice_id} not found.")
            current_status, seller_id = row
            if current_status not in ("draft", "pending_approval"):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Notice {notice_id} cannot be rejected from status '{current_status}'.",
                )
            cur.execute(
                """
                UPDATE notices
                SET status = 'rejected', reviewed_by = %s, review_comment = %s, updated_at = NOW()
                WHERE notice_id = %s
                RETURNING *
                """,
                (user["email"], body.comment, notice_id),
            )
            updated_row = cur.fetchone()
            cols = [d[0] for d in cur.description]
            cur.execute(
                """
                INSERT INTO audit_log (entity_type, entity_id, action, actor_email, actor_role, details_json)
                VALUES ('notice', %s, 'rejected', %s, %s, %s::jsonb)
                """,
                (
                    str(notice_id),
                    user["email"],
                    user["role"],
                    json.dumps({"seller_id": seller_id, "previous_status": current_status, "comment": body.comment}),
                ),
            )
        conn.commit()
    return _row_to_notice(updated_row, cols)


@router.get("/audit-log", summary="Immutable Governance Audit Log (Paginated)")
def get_audit_log(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    _user: dict = Depends(get_current_user),
):
    offset = (page - 1) * page_size
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM audit_log")
            total = cur.fetchone()[0]
            cur.execute(
                """
                SELECT audit_id, entity_type, entity_id, action, actor_email, actor_role, details_json, created_at
                FROM audit_log
                ORDER BY audit_id DESC
                LIMIT %s OFFSET %s
                """,
                (page_size, offset),
            )
            rows = cur.fetchall()
            cols = [d[0] for d in cur.description]
    items = []
    for r in rows:
        d = dict(zip(cols, r))
        d["created_at"] = d["created_at"].isoformat() if d["created_at"] else None
        items.append(d)
    return {"total": total, "page": page, "page_size": page_size, "items": items}
