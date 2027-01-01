import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowLeft, FilePlus2, Search } from "lucide-react";
import { ApiError, apiFetch, fmtLabel, fmtNum, fmtPct } from "../api/client";
import { EvidenceChip } from "../components/EvidenceChip";
import { PanelError, SkeletonBlock } from "../components/PanelState";

interface SellerRow {
  seller_id: string;
  canonical_city: string | null;
  canonical_state: string | null;
  total_orders: number;
  review_count: number;
  avg_review_score: number | null;
  low_review_rate: number | null;
  late_delivery_rate: number | null;
  risk_status: string;
}

interface SellerDetailResp {
  seller: Record<string, string | number | null>;
  cause_summary: {
    main_cause: string;
    complaint_count: number;
    cause_share_percent: number;
  }[];
  top_issues: {
    main_cause: string;
    specific_issue: string;
    issue_count: number;
    avg_confidence: number | null;
  }[];
  evidence_reviews: {
    review_record_id: string;
    order_id: string;
    review_score: number;
    main_cause: string;
    specific_issue: string;
    confidence: number | null;
    evidence_text: string | null;
  }[];
}

interface TrendPoint {
  month: string;
  orders: number;
  low_review_rate: number | null;
  late_delivery_rate: number | null;
  avg_review_score: number | null;
}

interface KgSubgraph {
  seller?: { seller_id: string };
  categories?: { category_name: string }[];
  issues?: { specific_issue: string; main_cause: string; review_count: number }[];
  policies?: { clause_id: string; title: string; severity: string }[];
  evidence_reviews?: {
    review_record_id: string;
    review_score: number;
    evidence_text: string;
  }[];
}

const BRAZIL_STATES = [
  "", "SP", "RJ", "MG", "PR", "SC", "RS", "BA", "GO", "ES", "DF", "PE", "CE",
];

const CAUSE_COLOR: Record<string, string> = {
  logistics: "var(--cause-logistics)",
  product_quality: "var(--cause-quality)",
  seller_behavior: "var(--cause-seller)",
};

export function SellersPage() {
  const { sellerId } = useParams();
  const navigate = useNavigate();

  // List state
  const [sellers, setSellers] = useState<SellerRow[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState(false);
  const [search, setSearch] = useState("");
  const [riskFilter, setRiskFilter] = useState<
    "" | "normal" | "attention_required"
  >("");
  const [stateFilter, setStateFilter] = useState("");

  // Independent right-pane section states
  const [detail, setDetail] = useState<SellerDetailResp | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState(false);

  const [trend, setTrend] = useState<TrendPoint[]>([]);
  const [trendLoading, setTrendLoading] = useState(false);
  const [trendError, setTrendError] = useState(false);

  const [kg, setKg] = useState<KgSubgraph | null>(null);
  const [kgLoading, setKgLoading] = useState(false);
  const [kgError, setKgError] = useState(false);

  const [activeCause, setActiveCause] = useState<string | null>(null);
  const [highlightedReviewId, setHighlightedReviewId] = useState<string | null>(
    null
  );
  const [drafting, setDrafting] = useState(false);
  const [draftError, setDraftError] = useState<string | null>(null);

  const loadList = useCallback(() => {
    setListLoading(true);
    setListError(false);
    const qs = new URLSearchParams({
      page: "1",
      page_size: "40",
      sort_by: "low_review_rate",
    });
    if (riskFilter) qs.set("risk_status", riskFilter);
    if (stateFilter) qs.set("state", stateFilter);
    if (search.trim()) qs.set("search", search.trim());

    apiFetch<{ items: SellerRow[] }>(`/metrics/sellers?${qs.toString()}`)
      .then((res) => setSellers(res.items || []))
      .catch(() => setListError(true))
      .finally(() => setListLoading(false));
  }, [riskFilter, stateFilter, search]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  const loadDetail = useCallback((id: string) => {
    setDetailLoading(true);
    setDetailError(false);
    setDetail(null);
    apiFetch<SellerDetailResp>(`/sellers/${encodeURIComponent(id)}/metrics`)
      .then((res) => {
        setDetail(res);
        setActiveCause(res.cause_summary?.[0]?.main_cause || null);
      })
      .catch(() => setDetailError(true))
      .finally(() => setDetailLoading(false));
  }, []);

  const loadTrend = useCallback((id: string) => {
    setTrendLoading(true);
    setTrendError(false);
    setTrend([]);
    apiFetch<{ points: TrendPoint[] }>(
      `/sellers/${encodeURIComponent(id)}/trend`
    )
      .then((res) => setTrend(res.points || []))
      .catch(() => setTrendError(true))
      .finally(() => setTrendLoading(false));
  }, []);

  const loadKg = useCallback((id: string) => {
    setKgLoading(true);
    setKgError(false);
    setKg(null);
    apiFetch<KgSubgraph>(
      `/kg/sellers/${encodeURIComponent(id)}?limit_reviews=5`
    )
      .then(setKg)
      .catch(() => setKgError(true))
      .finally(() => setKgLoading(false));
  }, []);

  useEffect(() => {
    if (!sellerId) return;
    setDraftError(null);
    setHighlightedReviewId(null);
    loadDetail(sellerId);
    loadTrend(sellerId);
    loadKg(sellerId);
  }, [sellerId, loadDetail, loadTrend, loadKg]);

  const handleDraftNotice = async () => {
    if (!sellerId) return;
    setDrafting(true);
    setDraftError(null);
    try {
      const created = await apiFetch<{ notice_id: number }>(
        `/notices/${encodeURIComponent(sellerId)}/draft`,
        {
          method: "POST",
          body: JSON.stringify({ use_llm: true }),
        }
      );
      navigate(`/notices/${created.notice_id}`);
    } catch (err) {
      setDraftError(
        err instanceof ApiError
          ? err.message
          : "Couldn't draft an improvement notice right now."
      );
    } finally {
      setDrafting(false);
    }
  };

  const filteredEvidence = useMemo(() => {
    const all = detail?.evidence_reviews || [];
    if (!activeCause) return all;
    const matches = all.filter((r) => r.main_cause === activeCause);
    return matches.length > 0 ? matches : all;
  }, [detail, activeCause]);

  // Compute connector path start X based on clicked cause segment center
  const connectorStartX = useMemo(() => {
    const list = detail?.cause_summary || [];
    if (list.length === 0 || !activeCause) return 150;
    const total = list.reduce((a, c) => a + c.complaint_count, 0) || 1;
    let cursor = 0;
    for (const c of list) {
      const w = (c.complaint_count / total) * 600;
      if (c.main_cause === activeCause) return cursor + w / 2;
      cursor += w;
    }
    return 150;
  }, [detail, activeCause]);

  const scrollToReview = (reviewId: string) => {
    setActiveCause(null);
    setHighlightedReviewId(reviewId);
    requestAnimationFrame(() => {
      const el = document.getElementById(`ev-${reviewId}`);
      if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  };

  // Manual hand-composed SVG graph coordinates
  const graphData = useMemo(() => {
    const issues = (kg?.issues || []).slice(0, 4);
    const reviews = (kg?.evidence_reviews || []).slice(0, 5);
    const cx = 310;
    const cy = 120;
    const leftNodes = issues.map((iss, i) => ({
      key: `iss-${i}`,
      label: fmtLabel(iss.specific_issue),
      sub: `${iss.review_count} cases`,
      x: 110,
      y:
        issues.length === 1
          ? cy
          : 44 + (i * 152) / Math.max(1, issues.length - 1),
    }));
    const rightNodes = reviews.map((rev, i) => ({
      key: rev.review_record_id,
      label: `${rev.review_record_id.slice(0, 8)}`,
      sub: `${rev.review_score}/5`,
      x: 510,
      y:
        reviews.length === 1
          ? cy
          : 36 + (i * 168) / Math.max(1, reviews.length - 1),
    }));
    return { cx, cy, leftNodes, rightNodes };
  }, [kg]);

  const s = detail?.seller;
  const riskStatus = String(s?.risk_status || "insufficient_data");

  return (
    <div className={`split-view${sellerId ? " has-selection" : ""}`}>
      {/* Left pane: seller list */}
      <aside className="split-list" aria-label="Seller list">
        <div className="split-list-filters">
          <div className="search-box" style={{ width: "100%" }}>
            <Search size={14} aria-hidden="true" />
            <input
              type="search"
              className="input"
              placeholder="Search seller ID or city…"
              aria-label="Search seller ID or city"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          <div
            className="segmented"
            role="group"
            aria-label="Filter by risk status"
            style={{ width: "100%", display: "grid", gridTemplateColumns: "1fr 1fr 1.35fr" }}
          >
            <button
              type="button"
              className={`segmented-btn${riskFilter === "" ? " active" : ""}`}
              onClick={() => setRiskFilter("")}
            >
              All
            </button>
            <button
              type="button"
              className={`segmented-btn${riskFilter === "normal" ? " active" : ""}`}
              onClick={() => setRiskFilter("normal")}
            >
              Normal
            </button>
            <button
              type="button"
              className={`segmented-btn${
                riskFilter === "attention_required" ? " active" : ""
              }`}
              onClick={() => setRiskFilter("attention_required")}
            >
              Attention
            </button>
          </div>

          <select
            className="select"
            aria-label="Filter by state"
            value={stateFilter}
            onChange={(e) => setStateFilter(e.target.value)}
          >
            <option value="">All states</option>
            {BRAZIL_STATES.filter(Boolean).map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
        </div>

        <div className="split-list-scroll">
          {listLoading ? (
            <div style={{ padding: 14, display: "flex", flexDirection: "column", gap: 10 }}>
              {Array.from({ length: 8 }).map((_, i) => (
                <SkeletonBlock key={i} height={44} />
              ))}
            </div>
          ) : listError ? (
            <div style={{ padding: 14 }}>
              <PanelError message="Couldn't load sellers" onRetry={loadList} />
            </div>
          ) : sellers.length === 0 ? (
            <div
              style={{
                padding: 28,
                textAlign: "center",
                fontSize: "var(--text-sm)",
                color: "var(--ink-muted)",
              }}
            >
              No sellers match these filters
            </div>
          ) : (
            sellers.map((row) => {
              const active = row.seller_id === sellerId;
              const isRisk = row.risk_status === "attention_required";
              const latePct = Math.min(100, (row.late_delivery_rate ?? 0) * 100);
              return (
                <button
                  key={row.seller_id}
                  type="button"
                  className={`split-row${active ? " active" : ""}`}
                  onClick={() => navigate(`/sellers/${row.seller_id}`)}
                >
                  <div style={{ minWidth: 0 }}>
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: 7,
                        marginBottom: 2,
                      }}
                    >
                      <span
                        className={`status-dot ${isRisk ? "attention" : "resolved"}`}
                        aria-hidden="true"
                      />
                      <span
                        className="mono"
                        style={{
                          fontSize: "var(--text-xs)",
                          fontWeight: 500,
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {row.seller_id.slice(0, 14)}
                      </span>
                    </div>
                    <div
                      style={{
                        fontSize: "var(--text-xs)",
                        color: "var(--ink-muted)",
                        paddingLeft: 15,
                      }}
                    >
                      {row.canonical_city ? fmtLabel(row.canonical_city) : "—"}
                      {row.canonical_state ? `, ${row.canonical_state}` : ""}
                    </div>
                  </div>

                  <div style={{ width: 64, flexShrink: 0, textAlign: "right" }}>
                    <div
                      className="mono"
                      style={{
                        fontSize: "var(--text-xs)",
                        color: "var(--ink-muted)",
                        marginBottom: 3,
                      }}
                    >
                      {fmtPct(row.late_delivery_rate, 0)}
                    </div>
                    <div className="inline-bar-track" style={{ minWidth: 0 }}>
                      <div
                        className="inline-bar-fill"
                        style={{
                          width: `${latePct}%`,
                          backgroundColor: isRisk
                            ? "var(--attention)"
                            : "var(--resolved)",
                        }}
                      />
                    </div>
                  </div>
                </button>
              );
            })
          )}
        </div>
      </aside>

      {/* Right pane: seller detail */}
      <section className="split-detail" aria-label="Seller details">
        {!sellerId ? (
          <div className="split-empty">Select a seller to see their evidence</div>
        ) : (
          <div className="split-detail-inner">
            <button
              type="button"
              className="btn btn-sm mobile-back-btn"
              onClick={() => navigate("/sellers")}
            >
              <ArrowLeft size={14} aria-hidden="true" />
              <span>All sellers</span>
            </button>

            {/* Header & Stats */}
            {detailLoading ? (
              <div style={{ marginBottom: 24, display: "flex", flexDirection: "column", gap: 12 }}>
                <SkeletonBlock width="60%" height={28} />
                <SkeletonBlock width="100%" height={56} />
              </div>
            ) : detailError || !detail ? (
              <div style={{ marginBottom: 20 }}>
                <PanelError
                  message="Couldn't load seller metrics"
                  onRetry={() => loadDetail(sellerId)}
                />
              </div>
            ) : (
              <>
                <header className="seller-header">
                  <div>
                    <div className="seller-id-title">{sellerId}</div>
                    <div
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 7,
                        marginTop: 6,
                        fontSize: "var(--text-sm)",
                        color: "var(--ink-muted)",
                      }}
                    >
                      <span
                        className={`status-dot ${
                          riskStatus === "attention_required"
                            ? "attention"
                            : "resolved"
                        }`}
                        aria-hidden="true"
                      />
                      <span>{fmtLabel(riskStatus)}</span>
                      {s?.canonical_city ? (
                        <span>
                          — {fmtLabel(String(s.canonical_city))}
                          {s.canonical_state ? `, ${String(s.canonical_state)}` : ""}
                        </span>
                      ) : null}
                    </div>
                  </div>

                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="btn"
                      onClick={() => navigate(`/seller-portal/${sellerId}`)}
                    >
                      Seller portal
                    </button>
                    <button
                      type="button"
                      className="btn btn-ink"
                      onClick={handleDraftNotice}
                      disabled={drafting}
                    >
                      <FilePlus2 size={15} aria-hidden="true" />
                      <span>
                        {drafting ? "Drafting…" : "Draft improvement notice"}
                      </span>
                    </button>
                  </div>
                </header>

                {draftError ? (
                  <p
                    className="login-error"
                    role="alert"
                    style={{ marginBottom: 14 }}
                  >
                    {draftError}
                  </p>
                ) : null}

                <div className="inline-stats">
                  <div>
                    <div className="inline-stat-label">Total orders</div>
                    <div className="inline-stat-value tabular">
                      {fmtNum(Number(s?.total_orders ?? 0))}
                    </div>
                  </div>
                  <div>
                    <div className="inline-stat-label">Review count</div>
                    <div className="inline-stat-value tabular">
                      {fmtNum(Number(s?.review_count ?? 0))}
                    </div>
                  </div>
                  <div>
                    <div className="inline-stat-label">Avg review score</div>
                    <div className="inline-stat-value tabular">
                      {s?.avg_review_score !== null &&
                      s?.avg_review_score !== undefined
                        ? Number(s.avg_review_score).toFixed(1)
                        : "—"}
                    </div>
                  </div>
                </div>

                {/* Causes & linked evidence */}
                <div className="detail-section">
                  <h2 className="detail-section-title">Causes & evidence</h2>
                  {detail.cause_summary.length === 0 ? (
                    <p
                      style={{
                        fontSize: "var(--text-sm)",
                        color: "var(--ink-muted)",
                      }}
                    >
                      No classified complaints recorded for this seller.
                    </p>
                  ) : (
                    <>
                      <div
                        className="cause-segmented-bar"
                        role="group"
                        aria-label="Complaint cause shares"
                      >
                        {detail.cause_summary.map((c) => {
                          const isActive = activeCause === c.main_cause;
                          const dimmed = activeCause !== null && !isActive;
                          return (
                            <button
                              key={c.main_cause}
                              type="button"
                              className={`cause-segment-btn${
                                dimmed ? " dimmed" : ""
                              }`}
                              style={{
                                width: `${Math.max(10, c.cause_share_percent)}%`,
                                backgroundColor:
                                  CAUSE_COLOR[c.main_cause] || "var(--ink)",
                              }}
                              onClick={() =>
                                setActiveCause((cur) =>
                                  cur === c.main_cause ? null : c.main_cause
                                )
                              }
                              aria-pressed={isActive}
                              title={`${fmtLabel(c.main_cause)}: ${c.complaint_count}`}
                            >
                              {fmtLabel(c.main_cause)} ({c.complaint_count})
                            </button>
                          );
                        })}
                      </div>

                      {/* Thin SVG connector thread linking clicked cause segment to evidence */}
                      <svg
                        className="connector-svg"
                        viewBox="0 0 600 28"
                        preserveAspectRatio="none"
                        aria-hidden="true"
                      >
                        <path
                          key={activeCause || "all"}
                          d={`M ${connectorStartX} 0 C ${connectorStartX} 18, 90 10, 90 28`}
                          className="connector-path"
                          style={
                            { "--thread-len": "560" } as React.CSSProperties
                          }
                        />
                      </svg>
                    </>
                  )}

                  {filteredEvidence.length > 0 ? (
                    <div className="evidence-grid">
                      {filteredEvidence.map((ev) => (
                        <EvidenceChip
                          key={ev.review_record_id}
                          id={`ev-${ev.review_record_id}`}
                          sourceType="review"
                          sourceId={ev.review_record_id}
                          snippet={ev.evidence_text || ""}
                          score={ev.confidence}
                          metaLabel={`${fmtLabel(ev.main_cause)} — ${fmtLabel(
                            ev.specific_issue
                          )} (score ${ev.review_score}/5)`}
                          highlighted={highlightedReviewId === ev.review_record_id}
                        />
                      ))}
                    </div>
                  ) : null}
                </div>
              </>
            )}

            {/* Monthly Trend */}
            <div className="detail-section">
              <h2 className="detail-section-title">Monthly trend</h2>
              {trendLoading ? (
                <SkeletonBlock width="100%" height={220} />
              ) : trendError ? (
                <PanelError
                  message="Couldn't load monthly trend"
                  onRetry={() => loadTrend(sellerId)}
                />
              ) : trend.length === 0 ? (
                <p
                  style={{
                    fontSize: "var(--text-sm)",
                    color: "var(--ink-muted)",
                  }}
                >
                  No monthly trend points available for this seller.
                </p>
              ) : (
                <div style={{ width: "100%", height: 220 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart
                      data={trend.map((pt) => ({
                        ...pt,
                        low_pct:
                          pt.low_review_rate !== null
                            ? Number((pt.low_review_rate * 100).toFixed(1))
                            : null,
                        late_pct:
                          pt.late_delivery_rate !== null
                            ? Number((pt.late_delivery_rate * 100).toFixed(1))
                            : null,
                      }))}
                      margin={{ top: 8, right: 16, left: -12, bottom: 4 }}
                    >
                      <CartesianGrid
                        strokeDasharray="2 3"
                        stroke="var(--line)"
                        vertical={false}
                      />
                      <XAxis
                        dataKey="month"
                        tick={{ fill: "var(--ink-muted)", fontSize: 12 }}
                        axisLine={{ stroke: "var(--line)" }}
                        tickLine={false}
                      />
                      <YAxis
                        tickFormatter={(v) => `${v}%`}
                        tick={{ fill: "var(--ink-muted)", fontSize: 12 }}
                        axisLine={false}
                        tickLine={false}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "var(--surface)",
                          border: "1px solid var(--line)",
                          borderRadius: "4px",
                          fontFamily: "var(--font-mono)",
                          fontSize: "12px",
                        }}
                      />
                      <Line
                        type="monotone"
                        dataKey="low_pct"
                        name="Low review %"
                        stroke="var(--attention)"
                        strokeWidth={2}
                        dot={{ r: 2.5 }}
                        connectNulls
                      />
                      <Line
                        type="monotone"
                        dataKey="late_pct"
                        name="Late delivery %"
                        stroke="var(--evidence)"
                        strokeWidth={2}
                        dot={{ r: 2.5 }}
                        connectNulls
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            {/* Manually-composed Knowledge Graph panel */}
            <div className="detail-section">
              <h2 className="detail-section-title">Linked evidence graph</h2>
              {kgLoading ? (
                <SkeletonBlock width="100%" height={200} />
              ) : kgError ? (
                <PanelError
                  message="Couldn't load knowledge graph"
                  onRetry={() => loadKg(sellerId)}
                />
              ) : !kg ||
                (graphData.leftNodes.length === 0 &&
                  graphData.rightNodes.length === 0) ? (
                <p
                  style={{
                    fontSize: "var(--text-sm)",
                    color: "var(--ink-muted)",
                  }}
                >
                  No graph links recorded for this seller.
                </p>
              ) : (
                <>
                  <div className="kg-svg-wrap">
                    <svg
                      className="kg-svg"
                      viewBox="0 0 620 240"
                      role="img"
                      aria-label="Seller issue and review relationship graph"
                    >
                      {graphData.leftNodes.map((n) => (
                        <line
                          key={`line-${n.key}`}
                          x1={graphData.cx - 48}
                          y1={graphData.cy}
                          x2={n.x + 76}
                          y2={n.y}
                          stroke="var(--line-strong)"
                          strokeWidth="1.2"
                        />
                      ))}
                      {graphData.rightNodes.map((n) => (
                        <line
                          key={`rline-${n.key}`}
                          x1={graphData.cx + 48}
                          y1={graphData.cy}
                          x2={n.x - 62}
                          y2={n.y}
                          stroke="var(--evidence-border)"
                          strokeWidth="1.2"
                        />
                      ))}

                      {/* Central seller node */}
                      <g>
                        <rect
                          x={graphData.cx - 52}
                          y={graphData.cy - 22}
                          width="104"
                          height="44"
                          rx="4"
                          fill="var(--ink)"
                        />
                        <text
                          x={graphData.cx}
                          y={graphData.cy - 2}
                          textAnchor="middle"
                          fill="var(--canvas)"
                          style={{
                            fontFamily: "var(--font-body)",
                            fontSize: "11px",
                            fontWeight: 500,
                          }}
                        >
                          Seller
                        </text>
                        <text
                          x={graphData.cx}
                          y={graphData.cy + 13}
                          textAnchor="middle"
                          fill="var(--canvas)"
                          style={{
                            fontFamily: "var(--font-mono)",
                            fontSize: "10px",
                          }}
                        >
                          {sellerId.slice(0, 8)}
                        </text>
                      </g>

                      {/* Left issue nodes */}
                      {graphData.leftNodes.map((n) => (
                        <g key={n.key}>
                          <rect
                            x={n.x - 88}
                            y={n.y - 18}
                            width="164"
                            height="36"
                            rx="4"
                            fill="var(--surface)"
                            stroke="var(--line-strong)"
                          />
                          <text
                            x={n.x - 6}
                            y={n.y - 1}
                            textAnchor="middle"
                            fill="var(--ink)"
                            style={{ fontSize: "11px", fontWeight: 500 }}
                          >
                            {n.label.slice(0, 22)}
                          </text>
                          <text
                            x={n.x - 6}
                            y={n.y + 12}
                            textAnchor="middle"
                            fill="var(--ink-muted)"
                            style={{ fontSize: "10px" }}
                          >
                            {n.sub}
                          </text>
                        </g>
                      ))}

                      {/* Right review nodes (clickable -> scroll to evidence chip) */}
                      {graphData.rightNodes.map((n) => (
                        <g
                          key={n.key}
                          className="kg-node-btn"
                          onClick={() => scrollToReview(n.key)}
                          tabIndex={0}
                          role="button"
                          aria-label={`Jump to review ${n.key}`}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              scrollToReview(n.key);
                            }
                          }}
                        >
                          <rect
                            x={n.x - 62}
                            y={n.y - 15}
                            width="124"
                            height="30"
                            rx="4"
                            fill="var(--evidence-tint)"
                            stroke="var(--evidence)"
                          />
                          <text
                            x={n.x}
                            y={n.y + 4}
                            textAnchor="middle"
                            fill="var(--evidence)"
                            style={{
                              fontFamily: "var(--font-mono)",
                              fontSize: "10.5px",
                            }}
                          >
                            {n.label} ({n.sub})
                          </text>
                        </g>
                      ))}
                    </svg>
                  </div>

                  {/* Mobile simplified vertical list (<=480px) */}
                  <div className="kg-mobile-list">
                    {graphData.leftNodes.map((n) => (
                      <div
                        key={n.key}
                        style={{
                          fontSize: "var(--text-xs)",
                          padding: "8px 10px",
                          border: "1px solid var(--line)",
                          borderRadius: "var(--radius-sm)",
                        }}
                      >
                        Seller → <strong>{n.label}</strong> ({n.sub})
                      </div>
                    ))}
                    {graphData.rightNodes.map((n) => (
                      <button
                        key={n.key}
                        type="button"
                        className="btn btn-sm"
                        style={{ justifyContent: "flex-start" }}
                        onClick={() => scrollToReview(n.key)}
                      >
                        <span className="mono">
                          Seller → {n.label} ({n.sub})
                        </span>
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
