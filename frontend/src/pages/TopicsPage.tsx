import { useCallback, useEffect, useState } from "react";
import { apiFetch, fmtLabel, fmtNum, fmtPct } from "../api/client";
import { EvidenceChip } from "../components/EvidenceChip";
import { PanelError, SkeletonBlock } from "../components/PanelState";

interface TopicItem {
  main_cause: string;
  specific_issue: string;
  review_count: number;
  avg_review_score: number | null;
  avg_confidence: number | null;
  top_terms: string[];
  sample_reviews: {
    review_record_id: string;
    review_score: number;
    evidence_text: string;
    category_name: string | null;
  }[];
}

const CAUSE_OPTIONS = [
  { key: "", label: "All causes" },
  { key: "logistics", label: "Logistics" },
  { key: "product_quality", label: "Product quality" },
  { key: "seller_behavior", label: "Seller behavior" },
];

const CAUSE_DOT: Record<string, string> = {
  logistics: "var(--cause-logistics)",
  product_quality: "var(--cause-quality)",
  seller_behavior: "var(--cause-seller)",
};

export function TopicsPage() {
  const [topics, setTopics] = useState<TopicItem[]>([]);
  const [causeFilter, setCauseFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    setError(false);
    const qs = new URLSearchParams();
    if (causeFilter) qs.set("main_cause", causeFilter);
    if (categoryFilter.trim()) qs.set("category", categoryFilter.trim());
    const suffix = qs.toString() ? `?${qs.toString()}` : "";

    apiFetch<{ topics: TopicItem[] }>(`/metrics/topics${suffix}`)
      .then((res) => setTopics(res.topics || []))
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, [causeFilter, categoryFilter]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div>
      <div
        className="panel"
        style={{
          padding: "12px 16px",
          marginBottom: 18,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
          flexWrap: "wrap",
        }}
      >
        <div className="segmented" role="group" aria-label="Filter topics by cause">
          {CAUSE_OPTIONS.map((opt) => (
            <button
              key={opt.key}
              type="button"
              className={`segmented-btn${causeFilter === opt.key ? " active" : ""}`}
              onClick={() => setCauseFilter(opt.key)}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <input
          type="text"
          className="input"
          style={{ width: 220 }}
          placeholder="Category filter (optional)…"
          aria-label="Filter topics by category"
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
        />
      </div>

      {loading ? (
        <div className="topics-grid">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="detail-section">
              <SkeletonBlock width="50%" height={22} />
              <div style={{ marginTop: 12 }}>
                <SkeletonBlock width="100%" height={76} />
              </div>
            </div>
          ))}
        </div>
      ) : error ? (
        <PanelError message="Couldn't load topic clusters" onRetry={load} />
      ) : topics.length === 0 ? (
        <div
          className="panel"
          style={{
            padding: "36px 16px",
            textAlign: "center",
            color: "var(--ink-muted)",
            fontSize: "var(--text-sm)",
          }}
        >
          No topic clusters match these filters
        </div>
      ) : (
        <div className="topics-grid">
          {topics.map((t) => {
            const confPct = Math.min(100, (t.avg_confidence ?? 0) * 100);
            return (
              <article
                className="detail-section"
                key={`${t.main_cause}-${t.specific_issue}`}
                style={{ marginBottom: 0, display: "flex", flexDirection: "column", gap: 12 }}
              >
                <div
                  style={{
                    display: "flex",
                    alignItems: "flex-start",
                    justifyContent: "space-between",
                    gap: 12,
                  }}
                >
                  <div>
                    <h2
                      className="serif"
                      style={{ fontSize: "var(--text-lg)", fontWeight: 600, lineHeight: 1.2 }}
                    >
                      {fmtLabel(t.specific_issue)}
                    </h2>
                    <div
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 6,
                        marginTop: 4,
                        fontSize: "var(--text-xs)",
                        color: "var(--ink-muted)",
                      }}
                    >
                      <span
                        className="status-dot"
                        style={{
                          backgroundColor: CAUSE_DOT[t.main_cause] || "var(--ink)",
                        }}
                        aria-hidden="true"
                      />
                      <span>{fmtLabel(t.main_cause)}</span>
                    </div>
                  </div>
                  <span className="status-chip mono">
                    {fmtNum(t.review_count)} reviews
                  </span>
                </div>

                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "auto 1fr",
                    gap: "6px 20px",
                    alignItems: "center",
                    fontSize: "var(--text-xs)",
                    color: "var(--ink-muted)",
                  }}
                >
                  <span>
                    Avg score:{" "}
                    <strong className="mono" style={{ color: "var(--ink)" }}>
                      {t.avg_review_score !== null
                        ? t.avg_review_score.toFixed(1)
                        : "—"}
                    </strong>
                  </span>
                  <div className="inline-bar-cell">
                    <span>Conf.</span>
                    <div className="inline-bar-track" aria-hidden="true">
                      <div
                        className="inline-bar-fill"
                        style={{
                          width: `${confPct}%`,
                          backgroundColor: "var(--evidence)",
                        }}
                      />
                    </div>
                    <span className="mono" style={{ width: 38, textAlign: "right" }}>
                      {fmtPct(t.avg_confidence, 0)}
                    </span>
                  </div>
                </div>

                {t.top_terms.length > 0 ? (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                    {t.top_terms.map((term) => (
                      <span key={term} className="letter-driver-tag">
                        {term}
                      </span>
                    ))}
                  </div>
                ) : null}

                {t.sample_reviews.length > 0 ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: 8, marginTop: 2 }}>
                    {t.sample_reviews.map((sr) => (
                      <EvidenceChip
                        key={sr.review_record_id}
                        sourceType="review"
                        sourceId={sr.review_record_id}
                        snippet={sr.evidence_text}
                        score={sr.review_score}
                        metaLabel={`${fmtLabel(sr.category_name)} — score ${
                          sr.review_score
                        }/5`}
                      />
                    ))}
                  </div>
                ) : null}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
