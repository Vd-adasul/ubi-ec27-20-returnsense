import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { apiFetch, fmtLabel, fmtNum, fmtPct } from "../api/client";
import { EvidenceChip } from "../components/EvidenceChip";
import { PanelError, SkeletonBlock } from "../components/PanelState";

interface SelfServiceResp {
  seller: Record<string, string | number | null>;
  marketplace_average: {
    avg_low_review_rate: number | null;
    avg_late_delivery_rate: number | null;
    avg_review_score: number | null;
  };
  improvement_checklist: {
    specific_issue: string;
    main_cause: string;
    issue_count: number;
    policy_clause: string;
    recommended_action: string;
  }[];
  evidence_reviews: {
    review_record_id: string;
    review_score: number;
    specific_issue: string;
    evidence_text: string | null;
  }[];
  notices: {
    notice_id: number;
    status: string;
    title: string;
    created_at: string | null;
    review_comment: string | null;
  }[];
}

const DEFAULT_SELLER_ID = "2a1348e9addc1af5aaa619b1a3679d6b";

export function SellerPortalPage() {
  const { sellerId } = useParams();
  const navigate = useNavigate();
  const activeId = sellerId || DEFAULT_SELLER_ID;

  const [inputId, setInputId] = useState(activeId);
  const [data, setData] = useState<SelfServiceResp | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  const load = useCallback((id: string) => {
    setLoading(true);
    setError(false);
    apiFetch<SelfServiceResp>(`/sellers/${encodeURIComponent(id)}/self-service`)
      .then(setData)
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    setInputId(activeId);
    load(activeId);
  }, [activeId, load]);

  const seller = data?.seller;
  const mkt = data?.marketplace_average;
  const risk = String(seller?.risk_status || "insufficient_data");

  return (
    <div>
      <form
        className="panel"
        style={{
          padding: "12px 16px",
          marginBottom: 20,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
          flexWrap: "wrap",
        }}
        onSubmit={(e) => {
          e.preventDefault();
          const trimmed = inputId.trim();
          if (trimmed) navigate(`/seller-portal/${trimmed}`);
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
          {seller ? (
            <>
              <span
                className={`status-dot ${
                  risk === "attention_required"
                    ? "attention"
                    : risk === "normal"
                    ? "resolved"
                    : "muted"
                }`}
                aria-hidden="true"
              />
              <span style={{ fontSize: "var(--text-sm)", fontWeight: 500 }}>
                {fmtLabel(risk)}
              </span>
              {seller.canonical_city ? (
                <span style={{ fontSize: "var(--text-xs)", color: "var(--ink-muted)" }}>
                  {fmtLabel(String(seller.canonical_city))}
                  {seller.canonical_state ? `, ${String(seller.canonical_state)}` : ""}
                </span>
              ) : null}
            </>
          ) : (
            <span style={{ fontSize: "var(--text-sm)", color: "var(--ink-muted)" }}>
              Partner scorecard preview
            </span>
          )}
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input
            type="text"
            className="input mono"
            style={{ width: 260 }}
            value={inputId}
            onChange={(e) => setInputId(e.target.value)}
            placeholder="Enter seller_id…"
            aria-label="Seller ID"
          />
          <button type="submit" className="btn btn-ink">
            Load scorecard
          </button>
        </div>
      </form>

      {loading ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <SkeletonBlock width="100%" height={132} />
          <SkeletonBlock width="100%" height={240} />
        </div>
      ) : error || !data || !seller || !mkt ? (
        <PanelError
          message="Couldn't load seller scorecard"
          onRetry={() => load(activeId)}
        />
      ) : (
        <>
          {/* Benchmark comparison hero */}
          <section className="detail-section" aria-label="Scorecard benchmarks">
            <h2 className="detail-section-title">
              Your store vs. marketplace average
            </h2>
            <div className="portal-bench-grid">
              <div>
                <div className="benchmark-metric-title">Low review rate</div>
                <div className="benchmark-pair">
                  <div className="benchmark-line">
                    <span>Your store</span>
                    <div className="inline-bar-track">
                      <div
                        className="inline-bar-fill"
                        style={{
                          width: `${Math.min(
                            100,
                            Number(seller.low_review_rate ?? 0) * 100
                          )}%`,
                          backgroundColor: "var(--attention)",
                        }}
                      />
                    </div>
                    <span className="mono" style={{ textAlign: "right" }}>
                      {fmtPct(seller.low_review_rate as number | null)}
                    </span>
                  </div>
                  <div className="benchmark-line">
                    <span>Market avg</span>
                    <div className="inline-bar-track">
                      <div
                        className="inline-bar-fill"
                        style={{
                          width: `${Math.min(
                            100,
                            (mkt.avg_low_review_rate ?? 0) * 100
                          )}%`,
                          backgroundColor: "var(--ink-subtle)",
                        }}
                      />
                    </div>
                    <span className="mono" style={{ textAlign: "right" }}>
                      {fmtPct(mkt.avg_low_review_rate)}
                    </span>
                  </div>
                </div>
              </div>

              <div>
                <div className="benchmark-metric-title">Late delivery rate</div>
                <div className="benchmark-pair">
                  <div className="benchmark-line">
                    <span>Your store</span>
                    <div className="inline-bar-track">
                      <div
                        className="inline-bar-fill"
                        style={{
                          width: `${Math.min(
                            100,
                            Number(seller.late_delivery_rate ?? 0) * 100
                          )}%`,
                          backgroundColor: "var(--evidence)",
                        }}
                      />
                    </div>
                    <span className="mono" style={{ textAlign: "right" }}>
                      {fmtPct(seller.late_delivery_rate as number | null)}
                    </span>
                  </div>
                  <div className="benchmark-line">
                    <span>Market avg</span>
                    <div className="inline-bar-track">
                      <div
                        className="inline-bar-fill"
                        style={{
                          width: `${Math.min(
                            100,
                            (mkt.avg_late_delivery_rate ?? 0) * 100
                          )}%`,
                          backgroundColor: "var(--ink-subtle)",
                        }}
                      />
                    </div>
                    <span className="mono" style={{ textAlign: "right" }}>
                      {fmtPct(mkt.avg_late_delivery_rate)}
                    </span>
                  </div>
                </div>
              </div>

              <div>
                <div className="benchmark-metric-title">Average rating</div>
                <div className="benchmark-pair">
                  <div className="benchmark-line">
                    <span>Your store</span>
                    <div className="inline-bar-track">
                      <div
                        className="inline-bar-fill"
                        style={{
                          width: `${Math.min(
                            100,
                            (Number(seller.avg_review_score ?? 0) / 5) * 100
                          )}%`,
                          backgroundColor: "var(--resolved)",
                        }}
                      />
                    </div>
                    <span className="mono" style={{ textAlign: "right" }}>
                      {seller.avg_review_score
                        ? Number(seller.avg_review_score).toFixed(1)
                        : "—"}
                    </span>
                  </div>
                  <div className="benchmark-line">
                    <span>Market avg</span>
                    <div className="inline-bar-track">
                      <div
                        className="inline-bar-fill"
                        style={{
                          width: `${Math.min(
                            100,
                            ((mkt.avg_review_score ?? 0) / 5) * 100
                          )}%`,
                          backgroundColor: "var(--ink-subtle)",
                        }}
                      />
                    </div>
                    <span className="mono" style={{ textAlign: "right" }}>
                      {mkt.avg_review_score !== null
                        ? mkt.avg_review_score.toFixed(1)
                        : "—"}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <div className="topics-grid" style={{ marginBottom: 18 }}>
            {/* Improvement checklist */}
            <section className="detail-section" style={{ marginBottom: 0 }}>
              <h2 className="detail-section-title">
                Prioritized improvement checklist
              </h2>
              {data.improvement_checklist.length === 0 ? (
                <p style={{ fontSize: "var(--text-sm)", color: "var(--ink-muted)" }}>
                  No recurring complaint drivers flagged for this seller.
                </p>
              ) : (
                <div className="letter-policies">
                  {data.improvement_checklist.map((item) => (
                    <div
                      key={item.specific_issue}
                      className="letter-policy-row"
                    >
                      <div className="letter-policy-head">
                        <span className="letter-clause-tag mono">
                          {item.policy_clause}
                        </span>
                        <strong className="letter-policy-title">
                          {fmtLabel(item.specific_issue)}
                        </strong>
                        <span className="letter-policy-severity mono">
                          {fmtNum(item.issue_count)} cases
                        </span>
                      </div>
                      <p className="letter-policy-desc">
                        {item.recommended_action}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* Recent evidence */}
            <section className="detail-section" style={{ marginBottom: 0 }}>
              <h2 className="detail-section-title">Supporting review evidence</h2>
              {data.evidence_reviews.length === 0 ? (
                <p style={{ fontSize: "var(--text-sm)", color: "var(--ink-muted)" }}>
                  No recent complaint evidence available.
                </p>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {data.evidence_reviews.map((ev) => (
                    <EvidenceChip
                      key={ev.review_record_id}
                      sourceType="review"
                      sourceId={ev.review_record_id}
                      snippet={ev.evidence_text || ""}
                      score={ev.review_score}
                      metaLabel={`${fmtLabel(ev.specific_issue)} — score ${
                        ev.review_score
                      }/5`}
                    />
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* Notice history */}
          <section className="panel" aria-label="Notice history">
            <div style={{ padding: "14px 16px", borderBottom: "1px solid var(--line)" }}>
              <h2 style={{ fontSize: "var(--text-base)", fontWeight: 600 }}>
                Improvement notice history
              </h2>
            </div>
            {data.notices.length === 0 ? (
              <p
                style={{
                  padding: "24px 16px",
                  fontSize: "var(--text-sm)",
                  color: "var(--ink-muted)",
                }}
              >
                No notices issued or pending for this seller.
              </p>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Notice ID</th>
                      <th>Title</th>
                      <th>Status</th>
                      <th>Manager comment</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.notices.map((n) => (
                      <tr key={n.notice_id}>
                        <td className="mono">#{n.notice_id}</td>
                        <td style={{ fontWeight: 500 }}>{n.title}</td>
                        <td>
                          <span className={`status-chip ${n.status}`}>
                            {fmtLabel(n.status)}
                          </span>
                        </td>
                        <td style={{ color: "var(--ink-muted)" }}>
                          {n.review_comment || "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
