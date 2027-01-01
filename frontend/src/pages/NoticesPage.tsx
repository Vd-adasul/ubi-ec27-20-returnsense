import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, ChevronDown, ChevronRight, Search } from "lucide-react";
import {
  ApiError,
  apiFetch,
  fmtDateTimeMono,
  fmtLabel,
} from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { EvidenceChip } from "../components/EvidenceChip";
import { ApprovalStamp } from "../components/ApprovalStamp";
import { NoticeLetter } from "../components/NoticeLetter";
import { PanelError, SkeletonBlock } from "../components/PanelState";

interface NoticeCitation {
  review_record_id?: string;
  review_score?: number;
  main_cause?: string;
  specific_issue?: string;
  evidence_text?: string;
  confidence?: number;
}

interface AgentStep {
  step: number;
  tool: string;
  output_summary?: string;
  duration_ms?: number;
  status?: string;
}

interface NoticeItem {
  notice_id: number;
  seller_id: string;
  status: string;
  title: string;
  summary: string;
  notice_body: string;
  citations: NoticeCitation[];
  policy_clauses: { clause_id: string; title: string; severity: string }[];
  agent_trace: AgentStep[];
  created_by: string | null;
  reviewed_by: string | null;
  review_comment: string | null;
  created_at: string | null;
  updated_at: string | null;
}

interface AuditEntry {
  audit_id: number;
  entity_type: string;
  entity_id: string;
  action: string;
  actor_email: string;
  actor_role: string;
  created_at: string | null;
}

const STATUS_TABS = [
  { key: "", label: "All" },
  { key: "draft", label: "Draft" },
  { key: "pending_approval", label: "Pending" },
  { key: "issued", label: "Issued" },
  { key: "rejected", label: "Rejected" },
];

export function NoticesPage() {
  const { noticeId } = useParams();
  const navigate = useNavigate();
  const { user, isApprover } = useAuth();

  const [tab, setTab] = useState<"notices" | "audit">("notices");

  // Notices list
  const [notices, setNotices] = useState<NoticeItem[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");
  const [sellerSearch, setSellerSearch] = useState("");

  // Selected notice detail
  const [selected, setSelected] = useState<NoticeItem | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState(false);
  const [traceOpen, setTraceOpen] = useState(false);

  // Approval action state
  const [comment, setComment] = useState("");
  const [acting, setActing] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [stampedState, setStampedState] = useState<{
    noticeId: number;
    variant: "issued" | "rejected";
    animate: boolean;
  } | null>(null);
  const [recentExcerpt, setRecentExcerpt] = useState<string | null>(null);

  // Audit ledger
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [auditTotal, setAuditTotal] = useState(0);
  const [auditPage, setAuditPage] = useState(1);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditError, setAuditError] = useState(false);
  const auditPageSize = 25;

  const loadList = useCallback(() => {
    setListLoading(true);
    setListError(false);
    const qs = new URLSearchParams({ page: "1", page_size: "50" });
    if (statusFilter) qs.set("status", statusFilter);
    if (sellerSearch.trim()) qs.set("seller_id", sellerSearch.trim());

    apiFetch<{ items: NoticeItem[] }>(`/notices?${qs.toString()}`)
      .then((res) => setNotices(res.items || []))
      .catch(() => setListError(true))
      .finally(() => setListLoading(false));
  }, [statusFilter, sellerSearch]);

  const loadDetail = useCallback((id: string) => {
    setDetailLoading(true);
    setDetailError(false);
    setActionError(null);
    apiFetch<NoticeItem>(`/notices/${encodeURIComponent(id)}`)
      .then((res) => {
        setSelected(res);
        setStampedState((prev) =>
          prev && prev.noticeId === res.notice_id ? prev : null
        );
      })
      .catch(() => setDetailError(true))
      .finally(() => setDetailLoading(false));
  }, []);

  const loadAudit = useCallback(() => {
    setAuditLoading(true);
    setAuditError(false);
    apiFetch<{ total: number; items: AuditEntry[] }>(
      `/audit-log?page=${auditPage}&page_size=${auditPageSize}`
    )
      .then((res) => {
        setAudit(res.items || []);
        setAuditTotal(res.total || 0);
      })
      .catch(() => setAuditError(true))
      .finally(() => setAuditLoading(false));
  }, [auditPage]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    if (noticeId) {
      setRecentExcerpt(null);
      loadDetail(noticeId);
    } else {
      setSelected(null);
    }
  }, [noticeId, loadDetail]);

  useEffect(() => {
    if (tab === "audit") loadAudit();
  }, [tab, loadAudit]);

  const handleAction = async (action: "approve" | "reject") => {
    if (!selected) return;
    setActing(true);
    setActionError(null);
    try {
      const updated = await apiFetch<NoticeItem>(
        `/notices/${selected.notice_id}/${action}`,
        {
          method: "POST",
          body: JSON.stringify({ comment: comment.trim() }),
        }
      );
      setSelected(updated);
      setComment("");
      setStampedState({
        noticeId: updated.notice_id,
        variant: action === "approve" ? "issued" : "rejected",
        animate: true,
      });
      setRecentExcerpt(
        `${action === "approve" ? "Approved" : "Rejected"} by ${
          user?.full_name || user?.email || "approver"
        } — just now`
      );
      loadList();
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setActionError("You don't have permission to approve or reject notices.");
      } else if (err instanceof ApiError) {
        setActionError(err.message);
      } else {
        setActionError("Something went wrong while recording this decision.");
      }
    } finally {
      setActing(false);
    }
  };

  const showStamp =
    selected &&
    ((stampedState && stampedState.noticeId === selected.notice_id) ||
      selected.status === "issued" ||
      selected.status === "rejected");
  const stampVariant: "issued" | "rejected" =
    stampedState && stampedState.noticeId === selected?.notice_id
      ? stampedState.variant
      : selected?.status === "issued"
      ? "issued"
      : "rejected";
  const shouldAnimateStamp = Boolean(
    stampedState &&
      stampedState.noticeId === selected?.notice_id &&
      stampedState.animate
  );

  const canDecide =
    selected &&
    (selected.status === "draft" || selected.status === "pending_approval");
  const auditTotalPages = Math.max(1, Math.ceil(auditTotal / auditPageSize));

  return (
    <div>
      <div className="notices-tabs" role="tablist" aria-label="Notices views">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "notices"}
          className={`notice-tab-btn${tab === "notices" ? " active" : ""}`}
          onClick={() => setTab("notices")}
        >
          Notices
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "audit"}
          className={`notice-tab-btn${tab === "audit" ? " active" : ""}`}
          onClick={() => setTab("audit")}
        >
          Audit ledger
        </button>
      </div>

      {tab === "audit" ? (
        <div className="audit-ledger-wrap">
          <div className="panel">
            {auditLoading ? (
              <div style={{ padding: 16, display: "flex", flexDirection: "column", gap: 10 }}>
                {Array.from({ length: 8 }).map((_, i) => (
                  <SkeletonBlock key={i} height={26} />
                ))}
              </div>
            ) : auditError ? (
              <div style={{ padding: 16 }}>
                <PanelError
                  message="Couldn't load audit ledger"
                  onRetry={loadAudit}
                />
              </div>
            ) : audit.length === 0 ? (
              <div
                style={{
                  padding: 36,
                  textAlign: "center",
                  color: "var(--ink-muted)",
                  fontSize: "var(--text-sm)",
                }}
              >
                No audit entries recorded yet
              </div>
            ) : (
              <>
                <div style={{ overflowX: "auto" }}>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Action</th>
                        <th>User</th>
                        <th>Notice ID</th>
                        <th>Timestamp</th>
                      </tr>
                    </thead>
                    <tbody>
                      {audit.map((a) => (
                        <tr key={a.audit_id}>
                          <td style={{ fontWeight: 500 }}>{fmtLabel(a.action)}</td>
                          <td>{a.actor_email}</td>
                          <td className="mono">#{a.entity_id}</td>
                          <td className="mono" style={{ fontSize: "var(--text-xs)" }}>
                            {fmtDateTimeMono(a.created_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="table-footer">
                  <span className="mono">
                    Page {auditPage} of {auditTotalPages}
                  </span>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={auditPage <= 1}
                      onClick={() => setAuditPage((p) => p - 1)}
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={auditPage >= auditTotalPages}
                      onClick={() => setAuditPage((p) => p + 1)}
                    >
                      Next
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>
        </div>
      ) : (
        <div
          className={`split-view notice-split${
            noticeId ? " has-selection" : ""
          }`}
        >
          {/* Left pane: notice list */}
          <aside className="split-list" aria-label="Notice list">
            <div className="split-list-filters">
              <div
                className="segmented"
                role="group"
                aria-label="Filter notices by status"
                style={{ width: "100%", overflowX: "auto" }}
              >
                {STATUS_TABS.map((st) => (
                  <button
                    key={st.key}
                    type="button"
                    className={`segmented-btn${
                      statusFilter === st.key ? " active" : ""
                    }`}
                    onClick={() => setStatusFilter(st.key)}
                  >
                    {st.label}
                  </button>
                ))}
              </div>

              <div className="search-box" style={{ width: "100%" }}>
                <Search size={14} aria-hidden="true" />
                <input
                  type="search"
                  className="input mono"
                  placeholder="Exact seller ID…"
                  aria-label="Search notices by seller ID"
                  value={sellerSearch}
                  onChange={(e) => setSellerSearch(e.target.value)}
                />
              </div>
            </div>

            <div className="split-list-scroll">
              {listLoading ? (
                <div style={{ padding: 14, display: "flex", flexDirection: "column", gap: 10 }}>
                  {Array.from({ length: 6 }).map((_, i) => (
                    <SkeletonBlock key={i} height={48} />
                  ))}
                </div>
              ) : listError ? (
                <div style={{ padding: 14 }}>
                  <PanelError
                    message="Couldn't load notices"
                    onRetry={loadList}
                  />
                </div>
              ) : notices.length === 0 ? (
                <div
                  style={{
                    padding: 28,
                    textAlign: "center",
                    fontSize: "var(--text-sm)",
                    color: "var(--ink-muted)",
                  }}
                >
                  No notices match these filters
                </div>
              ) : (
                notices.map((n) => {
                  const active = String(n.notice_id) === String(noticeId);
                  return (
                    <button
                      key={n.notice_id}
                      type="button"
                      className={`split-row${active ? " active" : ""}`}
                      onClick={() => navigate(`/notices/${n.notice_id}`)}
                    >
                      <div style={{ minWidth: 0 }}>
                        <div
                          className="mono"
                          style={{
                            fontSize: "var(--text-xs)",
                            fontWeight: 500,
                            marginBottom: 2,
                          }}
                        >
                          #{n.notice_id}
                        </div>
                        <div
                          className="mono"
                          style={{
                            fontSize: "var(--text-xs)",
                            color: "var(--ink-muted)",
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {n.seller_id.slice(0, 14)}
                        </div>
                      </div>

                      <div style={{ textAlign: "right", flexShrink: 0 }}>
                        <span className={`status-chip ${n.status}`}>
                          {fmtLabel(n.status)}
                        </span>
                        <div
                          className="mono"
                          style={{
                            fontSize: "11px",
                            color: "var(--ink-subtle)",
                            marginTop: 4,
                          }}
                        >
                          {n.created_at
                            ? n.created_at.slice(0, 10)
                            : "—"}
                        </div>
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </aside>

          {/* Right pane: notice letter + evidence + approval bar */}
          <section className="split-detail" aria-label="Notice detail">
            {!noticeId ? (
              <div className="split-empty">
                Select a notice to review its evidence
              </div>
            ) : detailLoading ? (
              <div className="split-detail-inner">
                <SkeletonBlock width="100%" height={280} />
              </div>
            ) : detailError || !selected ? (
              <div className="split-detail-inner">
                <PanelError
                  message="Couldn't load notice"
                  onRetry={() => loadDetail(noticeId)}
                />
              </div>
            ) : (
              <>
                <div className="split-detail-inner" style={{ flex: "1 0 auto" }}>
                  <button
                    type="button"
                    className="btn btn-sm mobile-back-btn"
                    onClick={() => navigate("/notices")}
                  >
                    <ArrowLeft size={14} aria-hidden="true" />
                    <span>All notices</span>
                  </button>

                  {/* Notice letter */}
                  <article className="notice-letter-wrap">
                    <NoticeLetter
                      body={selected.notice_body}
                      noticeId={selected.notice_id}
                      sellerId={selected.seller_id}
                      status={selected.status}
                    />

                    {showStamp ? (
                      <div
                        className={`notice-stamp-overlay${
                          shouldAnimateStamp ? " animate" : ""
                        }`}
                        style={!shouldAnimateStamp ? { opacity: 0.22 } : undefined}
                        aria-hidden="true"
                      >
                        <ApprovalStamp variant={stampVariant} size={172} />
                      </div>
                    ) : null}
                  </article>

                  {/* Cited review evidence */}
                  <div className="detail-section">
                    <h2 className="detail-section-title">
                      Cited review evidence ({selected.citations.length})
                    </h2>
                    {selected.citations.length === 0 ? (
                      <p style={{ fontSize: "var(--text-sm)", color: "var(--ink-muted)" }}>
                        No citations attached to this notice.
                      </p>
                    ) : (
                      <div className="evidence-grid">
                        {selected.citations.map((c, idx) => (
                          <EvidenceChip
                            key={`${c.review_record_id || idx}-${idx}`}
                            sourceType="review"
                            sourceId={c.review_record_id || `ref-${idx + 1}`}
                            snippet={c.evidence_text || ""}
                            score={c.confidence ?? c.review_score}
                            metaLabel={[
                              c.main_cause ? fmtLabel(c.main_cause) : null,
                              c.specific_issue ? fmtLabel(c.specific_issue) : null,
                              c.review_score !== undefined
                                ? `score ${c.review_score}/5`
                                : null,
                            ]
                              .filter(Boolean)
                              .join(" — ")}
                          />
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Collapsible agent trace */}
                  {selected.agent_trace.length > 0 ? (
                    <div style={{ marginBottom: 12 }}>
                      <button
                        type="button"
                        className="disclosure-toggle"
                        aria-expanded={traceOpen}
                        onClick={() => setTraceOpen((v) => !v)}
                      >
                        {traceOpen ? (
                          <ChevronDown size={13} aria-hidden="true" />
                        ) : (
                          <ChevronRight size={13} aria-hidden="true" />
                        )}
                        <span>How this was drafted</span>
                      </button>

                      {traceOpen ? (
                        <ol className="trace-list">
                          {selected.agent_trace.map((step) => (
                            <li key={step.step} className="trace-item">
                              <span className="mono" style={{ color: "var(--ink-subtle)" }}>
                                {String(step.step).padStart(2, "0")}
                              </span>
                              <span>
                                <span className="mono" style={{ fontWeight: 500 }}>
                                  {step.tool}
                                </span>
                                {step.output_summary
                                  ? ` — ${step.output_summary}`
                                  : ""}
                              </span>
                              <span className="mono" style={{ color: "var(--ink-subtle)" }}>
                                {step.duration_ms !== undefined
                                  ? `${step.duration_ms}ms`
                                  : ""}
                              </span>
                            </li>
                          ))}
                        </ol>
                      ) : null}
                    </div>
                  ) : null}
                </div>

                {/* Sticky approval bar */}
                <div className="approval-bar">
                  {actionError ? (
                    <p
                      role="alert"
                      style={{ fontSize: "var(--text-sm)", color: "var(--attention)" }}
                    >
                      {actionError}
                    </p>
                  ) : null}

                  {isApprover && canDecide ? (
                    <div className="approval-actions-row">
                      <textarea
                        rows={1}
                        className="textarea"
                        style={{ flex: 1, minHeight: 38, resize: "vertical" }}
                        placeholder="Decision comment (optional)"
                        aria-label="Decision comment"
                        value={comment}
                        onChange={(e) => setComment(e.target.value)}
                      />
                      <button
                        type="button"
                        className="btn btn-resolved"
                        disabled={acting}
                        onClick={() => handleAction("approve")}
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        className="btn btn-attention-outline"
                        disabled={acting}
                        onClick={() => handleAction("reject")}
                      >
                        Reject
                      </button>
                    </div>
                  ) : !isApprover ? (
                    <p style={{ fontSize: "var(--text-sm)", color: "var(--ink-muted)" }}>
                      Only approvers can issue or reject notices
                    </p>
                  ) : null}

                  <div className="audit-excerpt">
                    <span className={recentExcerpt ? "audit-excerpt-latest" : ""}>
                      {recentExcerpt
                        ? recentExcerpt
                        : selected.reviewed_by
                        ? `${fmtLabel(selected.status)} by ${selected.reviewed_by}${
                            selected.review_comment
                              ? ` — ${selected.review_comment}`
                              : ""
                          }`
                        : `Drafted by ${selected.created_by || "agent"}`}
                    </span>
                    <button
                      type="button"
                      className="text-action"
                      onClick={() => setTab("audit")}
                    >
                      View full audit log
                    </button>
                  </div>
                </div>
              </>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
