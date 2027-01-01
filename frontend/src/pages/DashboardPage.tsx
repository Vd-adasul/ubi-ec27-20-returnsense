import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ChevronDown, ChevronRight, ChevronUp, Search } from "lucide-react";
import { apiFetch, fmtDateTimeMono, fmtLabel, fmtNum, fmtPct } from "../api/client";
import { PanelError, SkeletonBlock } from "../components/PanelState";
import { useQuality } from "../components/QualityContext";

interface OverviewData {
  total_orders: number;
  total_reviews: number;
  low_review_count: number;
  low_review_rate: number;
  eligible_delivered_orders: number;
  late_orders: number;
  late_delivery_rate: number;
  total_sellers: number;
  sellers_at_risk: number;
  total_categories: number;
  pending_notices: number;
  issued_notices: number;
  cause_distribution: {
    main_cause: string;
    count: number;
    share_percent: number;
  }[];
}

interface CategoryItem {
  category_name: string;
  product_count: number;
  total_orders: number;
  review_count: number;
  avg_review_score: number | null;
  low_review_rate: number | null;
  late_delivery_rate: number | null;
  classified_complaint_count: number;
}

interface BenchmarkData {
  category: CategoryItem;
  marketplace_average: {
    avg_low_review_rate: number | null;
    avg_late_delivery_rate: number | null;
    avg_review_score: number | null;
  };
}

interface DelayCorrelationData {
  pearson_r: number | null;
  buckets: {
    bucket: string;
    order_count: number;
    avg_review_score: number | null;
    low_review_rate: number | null;
  }[];
}

type SortField =
  | "low_review_rate"
  | "late_delivery_rate"
  | "review_count"
  | "total_orders";

const SORT_OPTIONS: { key: SortField; label: string }[] = [
  { key: "low_review_rate", label: "Low review rate" },
  { key: "late_delivery_rate", label: "Late delivery" },
  { key: "review_count", label: "Review count" },
  { key: "total_orders", label: "Total orders" },
];

const CAUSE_COLOR: Record<string, string> = {
  logistics: "var(--cause-logistics)",
  product_quality: "var(--cause-quality)",
  seller_behavior: "var(--cause-seller)",
};

function lateBarColor(rate: number | null): string {
  const v = rate ?? 0;
  if (v >= 0.14) return "var(--attention)";
  if (v >= 0.08) return "var(--evidence)";
  return "var(--resolved)";
}

export function DashboardPage() {
  const quality = useQuality();

  // Hero overview state
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [overviewError, setOverviewError] = useState(false);

  // Category table state
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [catTotal, setCatTotal] = useState(0);
  const [catLoading, setCatLoading] = useState(true);
  const [catError, setCatError] = useState(false);
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<SortField>("low_review_rate");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const pageSize = 15;

  // Cause legend filter
  const [selectedCause, setSelectedCause] = useState<string | null>(null);
  const [causeCategorySet, setCauseCategorySet] = useState<Set<string> | null>(
    null
  );

  // Inline accordion benchmark cache
  const [expandedCat, setExpandedCat] = useState<string | null>(null);
  const [benchmarks, setBenchmarks] = useState<Record<string, BenchmarkData>>({});
  const [benchmarkLoading, setBenchmarkLoading] = useState<string | null>(null);
  const [benchmarkError, setBenchmarkError] = useState<string | null>(null);

  // Delay correlation state
  const [delay, setDelay] = useState<DelayCorrelationData | null>(null);
  const [delayLoading, setDelayLoading] = useState(true);
  const [delayError, setDelayError] = useState(false);

  const loadOverview = useCallback(() => {
    setOverviewLoading(true);
    setOverviewError(false);
    apiFetch<OverviewData>("/metrics/overview")
      .then(setOverview)
      .catch(() => setOverviewError(true))
      .finally(() => setOverviewLoading(false));
  }, []);

  const loadCategories = useCallback(() => {
    setCatLoading(true);
    setCatError(false);
    const qs = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
      sort_by: sortBy,
      sort_dir: sortDir,
    });
    if (search.trim()) qs.set("search", search.trim());
    apiFetch<{ total: number; items: CategoryItem[] }>(
      `/metrics/categories?${qs.toString()}`
    )
      .then((res) => {
        setCategories(res.items || []);
        setCatTotal(res.total || 0);
      })
      .catch(() => setCatError(true))
      .finally(() => setCatLoading(false));
  }, [page, sortBy, sortDir, search]);

  const loadDelay = useCallback(() => {
    setDelayLoading(true);
    setDelayError(false);
    apiFetch<DelayCorrelationData>("/metrics/delay-correlation")
      .then(setDelay)
      .catch(() => setDelayError(true))
      .finally(() => setDelayLoading(false));
  }, []);

  useEffect(() => {
    loadOverview();
    loadDelay();
  }, [loadOverview, loadDelay]);

  useEffect(() => {
    loadCategories();
  }, [loadCategories]);

  // When a cause legend chip is toggled, resolve categories that contain that cause
  useEffect(() => {
    if (!selectedCause) {
      setCauseCategorySet(null);
      return;
    }
    let active = true;
    apiFetch<{
      topics: {
        sample_reviews: { category_name: string | null }[];
      }[];
    }>(`/metrics/topics?main_cause=${encodeURIComponent(selectedCause)}`)
      .then((res) => {
        if (!active) return;
        const names = new Set<string>();
        for (const t of res.topics || []) {
          for (const sr of t.sample_reviews || []) {
            if (sr.category_name) names.add(sr.category_name.toLowerCase());
          }
        }
        setCauseCategorySet(names);
      })
      .catch(() => {
        if (active) setCauseCategorySet(null);
      });
    return () => {
      active = false;
    };
  }, [selectedCause]);

  const visibleCategories = useMemo(() => {
    if (!causeCategorySet || causeCategorySet.size === 0) return categories;
    return categories.filter((c) =>
      causeCategorySet.has(c.category_name.toLowerCase())
    );
  }, [categories, causeCategorySet]);

  const handleSort = (field: SortField) => {
    if (sortBy === field) {
      setSortDir((d) => (d === "desc" ? "asc" : "desc"));
    } else {
      setSortBy(field);
      setSortDir("desc");
    }
    setPage(1);
  };

  const toggleCategoryRow = async (categoryName: string) => {
    if (expandedCat === categoryName) {
      setExpandedCat(null);
      setBenchmarkError(null);
      return;
    }
    setExpandedCat(categoryName);
    setBenchmarkError(null);
    if (benchmarks[categoryName]) return;

    setBenchmarkLoading(categoryName);
    try {
      const data = await apiFetch<BenchmarkData>(
        `/metrics/categories/${encodeURIComponent(categoryName)}/benchmark`
      );
      setBenchmarks((prev) => ({ ...prev, [categoryName]: data }));
    } catch {
      setBenchmarkError(categoryName);
    } finally {
      setBenchmarkLoading(null);
    }
  };

  const clearFilters = () => {
    setSearch("");
    setSelectedCause(null);
    setCauseCategorySet(null);
    setPage(1);
  };

  // Arc math for the cause-mix SVG (single draw-in animation on mount)
  const arcData = useMemo(() => {
    const dist = overview?.cause_distribution || [];
    const totalCount = dist.reduce((acc, d) => acc + d.count, 0) || 1;
    const r = 74;
    const circ = 2 * Math.PI * r;
    let offset = 0;
    const segments = dist.map((d) => {
      const frac = d.count / totalCount;
      const len = Math.max(0, frac * circ - 2);
      const seg = {
        ...d,
        len,
        circ,
        dashoffset: -offset,
        color: CAUSE_COLOR[d.main_cause] || "var(--ink)",
      };
      offset += frac * circ;
      return seg;
    });
    return { r, circ, totalCount, segments };
  }, [overview]);

  const totalPages = Math.max(1, Math.ceil(catTotal / pageSize));
  const weakCorrelation =
    delay?.pearson_r !== null &&
    delay?.pearson_r !== undefined &&
    Math.abs(delay.pearson_r) < 0.4;

  return (
    <div>
      {/* Hero band: 40/60 split */}
      <section className="hero-band" aria-label="Marketplace overview">
        <div className="hero-stats">
          {overviewLoading ? (
            <>
              <div>
                <SkeletonBlock width="58%" height={44} />
                <div style={{ marginTop: 8 }}>
                  <SkeletonBlock width="42%" height={14} />
                </div>
              </div>
              <div>
                <SkeletonBlock width="52%" height={44} />
                <div style={{ marginTop: 8 }}>
                  <SkeletonBlock width="46%" height={14} />
                </div>
              </div>
            </>
          ) : overviewError || !overview ? (
            <PanelError
              message="Couldn't load overview metrics"
              onRetry={loadOverview}
            />
          ) : (
            <>
              <div>
                <div className="hero-stat-num tabular">
                  {fmtPct(overview.low_review_rate)}
                </div>
                <div className="hero-stat-label">Low review rate (1–2 stars)</div>
                <div className="hero-stat-sub tabular">
                  {fmtNum(overview.low_review_count)} of{" "}
                  {fmtNum(overview.total_reviews)} reviews
                </div>
              </div>
              <div>
                <div className="hero-stat-num tabular">
                  {fmtPct(overview.late_delivery_rate)}
                </div>
                <div className="hero-stat-label">Late delivery rate</div>
                <div className="hero-stat-sub tabular">
                  {fmtNum(overview.late_orders)} of{" "}
                  {fmtNum(overview.eligible_delivered_orders)} delivered orders
                </div>
              </div>
            </>
          )}
        </div>

        <div className="hero-chart-col">
          {overviewLoading ? (
            <>
              <SkeletonBlock width={190} height={190} radius="999px" />
              <div style={{ display: "flex", gap: 8 }}>
                <SkeletonBlock width={110} height={26} />
                <SkeletonBlock width={120} height={26} />
                <SkeletonBlock width={110} height={26} />
              </div>
            </>
          ) : overviewError || !overview ? (
            <PanelError
              message="Couldn't load cause mix"
              onRetry={loadOverview}
            />
          ) : (
            <>
              <div className="cause-arc-wrap">
                <svg
                  width="190"
                  height="190"
                  viewBox="0 0 190 190"
                  role="img"
                  aria-label="Classified complaint cause distribution"
                >
                  <circle
                    cx="95"
                    cy="95"
                    r={arcData.r}
                    fill="none"
                    stroke="var(--canvas-deep)"
                    strokeWidth="18"
                  />
                  <g transform="rotate(-90 95 95)">
                    {arcData.segments.map((seg) => {
                      const dimmed =
                        selectedCause !== null && selectedCause !== seg.main_cause;
                      return (
                        <circle
                          key={seg.main_cause}
                          cx="95"
                          cy="95"
                          r={arcData.r}
                          fill="none"
                          stroke={seg.color}
                          strokeWidth="18"
                          strokeDasharray={`${seg.len} ${arcData.circ}`}
                          strokeDashoffset={seg.dashoffset}
                          className="cause-arc-segment"
                          style={
                            {
                              opacity: dimmed ? 0.3 : 1,
                              "--arc-len": `${arcData.circ}`,
                              "--arc-target": `${seg.dashoffset}`,
                            } as React.CSSProperties
                          }
                        />
                      );
                    })}
                  </g>
                </svg>
                <div className="cause-arc-center">
                  <div className="cause-arc-total tabular">
                    {fmtNum(arcData.totalCount)}
                  </div>
                  <div className="cause-arc-caption">Complaints</div>
                </div>
              </div>

              <div className="cause-legend" role="group" aria-label="Filter by main cause">
                {overview.cause_distribution.map((c) => {
                  const active = selectedCause === c.main_cause;
                  return (
                    <button
                      key={c.main_cause}
                      type="button"
                      className={`cause-chip${active ? " active" : ""}`}
                      onClick={() =>
                        setSelectedCause((cur) =>
                          cur === c.main_cause ? null : c.main_cause
                        )
                      }
                      aria-pressed={active}
                    >
                      <span
                        className="status-dot"
                        style={{
                          backgroundColor:
                            CAUSE_COLOR[c.main_cause] || "var(--ink)",
                        }}
                        aria-hidden="true"
                      />
                      <span>{fmtLabel(c.main_cause)}</span>
                      <span className="mono">{c.share_percent.toFixed(0)}%</span>
                    </button>
                  );
                })}
              </div>
            </>
          )}
        </div>
      </section>

      {/* Collapsible data-quality strip */}
      <section className="quality-strip" aria-label="Data quality checks">
        <button
          type="button"
          className="quality-strip-bar"
          onClick={quality.toggleStrip}
          aria-expanded={quality.stripOpen}
        >
          <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <span className={`status-dot ${quality.healthState}`} aria-hidden="true" />
            <span>
              {quality.loading
                ? "Checking pipeline data quality…"
                : quality.error
                ? "Data quality checks unavailable"
                : `Data quality — ${quality.passedCount} of ${quality.totalCount} checks passing`}
            </span>
          </span>
          {quality.stripOpen ? (
            <ChevronUp size={16} aria-hidden="true" />
          ) : (
            <ChevronDown size={16} aria-hidden="true" />
          )}
        </button>

        {quality.stripOpen ? (
          <div className="quality-strip-body">
            {quality.error ? (
              <PanelError message={quality.error} onRetry={quality.refresh} />
            ) : quality.checks.length === 0 ? (
              <p style={{ fontSize: "var(--text-xs)", color: "var(--ink-muted)" }}>
                No quality check records returned.
              </p>
            ) : (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Check name</th>
                    <th>Table</th>
                    <th>Status</th>
                    <th>Last run</th>
                  </tr>
                </thead>
                <tbody>
                  {quality.checks.map((chk, idx) => {
                    const pass = String(chk.status).toUpperCase() === "PASS";
                    return (
                      <tr key={`${chk.check_name}-${idx}`}>
                        <td>{chk.check_name}</td>
                        <td style={{ color: "var(--ink-muted)" }}>
                          {chk.source_table}
                        </td>
                        <td>
                          <span
                            style={{
                              display: "inline-flex",
                              alignItems: "center",
                              gap: 6,
                              color: pass ? "var(--resolved)" : "var(--attention)",
                              fontWeight: 500,
                            }}
                          >
                            <span
                              className={`status-dot ${pass ? "resolved" : "attention"}`}
                              aria-hidden="true"
                            />
                            {pass ? "Pass" : "Fail"}
                          </span>
                        </td>
                        <td className="mono" style={{ fontSize: "var(--text-xs)" }}>
                          {fmtDateTimeMono(chk.checked_at)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        ) : null}
      </section>

      {/* Category performance table */}
      <section className="panel" aria-label="Category performance">
        <div className="table-toolbar">
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <div className="search-box">
              <Search size={14} aria-hidden="true" />
              <input
                type="search"
                className="input"
                placeholder="Filter categories…"
                aria-label="Filter categories"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </div>
            {selectedCause ? (
              <button
                type="button"
                className="cause-chip active"
                onClick={() => setSelectedCause(null)}
              >
                <span>Cause: {fmtLabel(selectedCause)}</span>
                <span aria-hidden="true">×</span>
              </button>
            ) : null}
          </div>

          <div className="sort-group" role="group" aria-label="Sort categories">
            {SORT_OPTIONS.map((opt) => {
              const active = sortBy === opt.key;
              return (
                <button
                  key={opt.key}
                  type="button"
                  className={`sort-btn${active ? " active" : ""}`}
                  onClick={() => handleSort(opt.key)}
                >
                  <span>{opt.label}</span>
                  {active ? (
                    sortDir === "desc" ? (
                      <ChevronDown size={13} aria-hidden="true" />
                    ) : (
                      <ChevronUp size={13} aria-hidden="true" />
                    )
                  ) : null}
                </button>
              );
            })}
          </div>
        </div>

        {catLoading ? (
          <div style={{ padding: 16, display: "flex", flexDirection: "column", gap: 10 }}>
            {Array.from({ length: 6 }).map((_, i) => (
              <SkeletonBlock key={i} height={28} />
            ))}
          </div>
        ) : catError ? (
          <div style={{ padding: 16 }}>
            <PanelError
              message="Couldn't load category metrics"
              onRetry={loadCategories}
            />
          </div>
        ) : visibleCategories.length === 0 ? (
          <div
            style={{
              padding: "36px 16px",
              textAlign: "center",
              color: "var(--ink-muted)",
              fontSize: "var(--text-sm)",
            }}
          >
            <p style={{ marginBottom: 8 }}>No categories match these filters</p>
            <button type="button" className="text-action" onClick={clearFilters}>
              Clear filters
            </button>
          </div>
        ) : (
          <>
            <div className="desktop-category-table" style={{ overflowX: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Category</th>
                    <th>Products</th>
                    <th>Orders</th>
                    <th>Avg score</th>
                    <th>Low review rate</th>
                    <th>Late delivery rate</th>
                    <th aria-label="Expand benchmark"></th>
                  </tr>
                </thead>
                <tbody>
                  {visibleCategories.map((cat) => {
                    const isOpen = expandedCat === cat.category_name;
                    const bm = benchmarks[cat.category_name];
                    const lowPct = Math.min(100, (cat.low_review_rate ?? 0) * 100);
                    const latePct = Math.min(100, (cat.late_delivery_rate ?? 0) * 100);

                    return (
                      <Fragment key={cat.category_name}>
                        <tr
                          className={`clickable${isOpen ? " accordion-open" : ""}`}
                          onClick={() => toggleCategoryRow(cat.category_name)}
                          tabIndex={0}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              toggleCategoryRow(cat.category_name);
                            }
                          }}
                          aria-expanded={isOpen}
                        >
                          <td style={{ fontWeight: 500 }}>
                            {fmtLabel(cat.category_name)}
                          </td>
                          <td className="tabular">{fmtNum(cat.product_count)}</td>
                          <td className="tabular">{fmtNum(cat.total_orders)}</td>
                          <td className="tabular">
                            {cat.avg_review_score !== null
                              ? cat.avg_review_score.toFixed(1)
                              : "—"}
                          </td>
                          <td>
                            <div className="inline-bar-cell">
                              <div className="inline-bar-track" aria-hidden="true">
                                <div
                                  className="inline-bar-fill"
                                  style={{
                                    width: `${lowPct}%`,
                                    backgroundColor:
                                      lowPct >= 20
                                        ? "var(--attention)"
                                        : "var(--evidence)",
                                  }}
                                />
                              </div>
                              <span className="tabular" style={{ width: 44, textAlign: "right" }}>
                                {fmtPct(cat.low_review_rate)}
                              </span>
                            </div>
                          </td>
                          <td>
                            <div className="inline-bar-cell">
                              <div className="inline-bar-track" aria-hidden="true">
                                <div
                                  className="inline-bar-fill"
                                  style={{
                                    width: `${latePct}%`,
                                    backgroundColor: lateBarColor(cat.late_delivery_rate),
                                  }}
                                />
                              </div>
                              <span className="tabular" style={{ width: 44, textAlign: "right" }}>
                                {fmtPct(cat.late_delivery_rate)}
                              </span>
                            </div>
                          </td>
                          <td style={{ width: 32, color: "var(--ink-subtle)" }}>
                            {isOpen ? (
                              <ChevronDown size={15} aria-hidden="true" />
                            ) : (
                              <ChevronRight size={15} aria-hidden="true" />
                            )}
                          </td>
                        </tr>

                        {isOpen ? (
                          <tr className="benchmark-row">
                            <td colSpan={7}>
                              {benchmarkLoading === cat.category_name ? (
                                <div style={{ display: "flex", gap: 24 }}>
                                  <SkeletonBlock width={280} height={42} />
                                  <SkeletonBlock width={280} height={42} />
                                </div>
                              ) : benchmarkError === cat.category_name ? (
                                <PanelError
                                  message="Couldn't load category benchmark"
                                  onRetry={() => {
                                    setExpandedCat(null);
                                    toggleCategoryRow(cat.category_name);
                                  }}
                                />
                              ) : bm ? (
                                <div className="benchmark-grid">
                                  <div>
                                    <div className="benchmark-metric-title">
                                      Low review rate vs. marketplace average
                                    </div>
                                    <div className="benchmark-pair">
                                      <div className="benchmark-line">
                                        <span>This category</span>
                                        <div className="inline-bar-track">
                                          <div
                                            className="inline-bar-fill"
                                            style={{
                                              width: `${Math.min(
                                                100,
                                                (bm.category.low_review_rate ?? 0) * 100
                                              )}%`,
                                              backgroundColor: "var(--evidence)",
                                            }}
                                          />
                                        </div>
                                        <span className="mono" style={{ textAlign: "right" }}>
                                          {fmtPct(bm.category.low_review_rate)}
                                        </span>
                                      </div>
                                      <div className="benchmark-line">
                                        <span>Marketplace average</span>
                                        <div className="inline-bar-track">
                                          <div
                                            className="inline-bar-fill"
                                            style={{
                                              width: `${Math.min(
                                                100,
                                                (bm.marketplace_average
                                                  .avg_low_review_rate ?? 0) * 100
                                              )}%`,
                                              backgroundColor: "var(--ink-subtle)",
                                            }}
                                          />
                                        </div>
                                        <span className="mono" style={{ textAlign: "right" }}>
                                          {fmtPct(
                                            bm.marketplace_average.avg_low_review_rate
                                          )}
                                        </span>
                                      </div>
                                    </div>
                                  </div>

                                  <div>
                                    <div className="benchmark-metric-title">
                                      Late delivery rate vs. marketplace average
                                    </div>
                                    <div className="benchmark-pair">
                                      <div className="benchmark-line">
                                        <span>This category</span>
                                        <div className="inline-bar-track">
                                          <div
                                            className="inline-bar-fill"
                                            style={{
                                              width: `${Math.min(
                                                100,
                                                (bm.category.late_delivery_rate ?? 0) * 100
                                              )}%`,
                                              backgroundColor: lateBarColor(
                                                bm.category.late_delivery_rate
                                              ),
                                            }}
                                          />
                                        </div>
                                        <span className="mono" style={{ textAlign: "right" }}>
                                          {fmtPct(bm.category.late_delivery_rate)}
                                        </span>
                                      </div>
                                      <div className="benchmark-line">
                                        <span>Marketplace average</span>
                                        <div className="inline-bar-track">
                                          <div
                                            className="inline-bar-fill"
                                            style={{
                                              width: `${Math.min(
                                                100,
                                                (bm.marketplace_average
                                                  .avg_late_delivery_rate ?? 0) * 100
                                              )}%`,
                                              backgroundColor: "var(--ink-subtle)",
                                            }}
                                          />
                                        </div>
                                        <span className="mono" style={{ textAlign: "right" }}>
                                          {fmtPct(
                                            bm.marketplace_average
                                              .avg_late_delivery_rate
                                          )}
                                        </span>
                                      </div>
                                    </div>
                                  </div>
                                </div>
                              ) : null}
                            </td>
                          </tr>
                        ) : null}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Mobile stacked card list (<=480px) */}
            <div className="mobile-category-list">
              {visibleCategories.map((cat) => (
                <div className="mobile-cat-card" key={cat.category_name}>
                  <div style={{ fontWeight: 600 }}>{fmtLabel(cat.category_name)}</div>
                  <div className="mobile-cat-kv">
                    <span>Products</span>
                    <span className="tabular">{fmtNum(cat.product_count)}</span>
                  </div>
                  <div className="mobile-cat-kv">
                    <span>Orders</span>
                    <span className="tabular">{fmtNum(cat.total_orders)}</span>
                  </div>
                  <div className="mobile-cat-kv">
                    <span>Avg score</span>
                    <span className="tabular">
                      {cat.avg_review_score !== null
                        ? cat.avg_review_score.toFixed(1)
                        : "—"}
                    </span>
                  </div>
                  <div className="mobile-cat-kv">
                    <span>Low review rate</span>
                    <span className="tabular">{fmtPct(cat.low_review_rate)}</span>
                  </div>
                  <div className="mobile-cat-kv">
                    <span>Late delivery rate</span>
                    <span className="tabular">{fmtPct(cat.late_delivery_rate)}</span>
                  </div>
                </div>
              ))}
            </div>

            <div className="table-footer">
              <span className="mono">
                Page {page} of {totalPages}
              </span>
              <div style={{ display: "flex", gap: 6 }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </button>
              </div>
            </div>
          </>
        )}
      </section>

      {/* Delay correlation panel */}
      <section className="panel delay-panel" aria-label="Delivery delay correlation">
        <h2 className="delay-title">
          Does a longer wait actually explain a lower rating?
        </h2>
        <p className="delay-sub">
          Average review score grouped by delivery variance against the promised date
          {delay?.pearson_r !== null && delay?.pearson_r !== undefined
            ? ` (Pearson r = ${delay.pearson_r.toFixed(3)})`
            : ""}.
        </p>

        {delayLoading ? (
          <SkeletonBlock width="100%" height={240} />
        ) : delayError || !delay ? (
          <PanelError
            message="Couldn't load delay correlation"
            onRetry={loadDelay}
          />
        ) : (
          <>
            <div className="delay-scroll">
              <div style={{ minWidth: 520, height: 240 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={delay.buckets}
                    margin={{ top: 8, right: 16, left: -12, bottom: 20 }}
                  >
                    <CartesianGrid
                      strokeDasharray="2 3"
                      stroke="var(--line)"
                      vertical={false}
                    />
                    <XAxis
                      dataKey="bucket"
                      tick={{ fill: "var(--ink-muted)", fontSize: 12 }}
                      axisLine={{ stroke: "var(--line)" }}
                      tickLine={false}
                      interval={0}
                      angle={-10}
                      textAnchor="end"
                      height={44}
                    />
                    <YAxis
                      domain={[1, 5]}
                      tick={{ fill: "var(--ink-muted)", fontSize: 12 }}
                      axisLine={false}
                      tickLine={false}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--surface)",
                        border: "1px solid var(--line)",
                        borderRadius: "4px",
                        fontSize: "12px",
                        color: "var(--ink)",
                      }}
                      formatter={(val: number, _name, item) => [
                        `${Number(val).toFixed(2)} / 5 (${fmtNum(
                          item.payload.order_count
                        )} orders)`,
                        "Avg score",
                      ]}
                    />
                    <Bar
                      dataKey="avg_review_score"
                      fill="var(--evidence)"
                      radius={[2, 2, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {weakCorrelation ? (
              <p className="delay-caveat">
                Correlation across all delivered orders is weak (|r| &lt; 0.4). Late
                delivery is associated with lower ratings at extreme delays, but does not
                by itself explain every poor review.
              </p>
            ) : null}
          </>
        )}
      </section>
    </div>
  );
}
