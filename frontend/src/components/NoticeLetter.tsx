import { useMemo, useState } from "react";
import { Check, Copy } from "lucide-react";
import { fmtLabel } from "../api/client";

interface NoticeLetterProps {
  body: string;
  noticeId: number;
  sellerId: string;
  status: string;
}

interface ParsedMetric {
  label: string;
  value: string;
}

interface ParsedEvidence {
  reviewId: string;
  meta: string;
  quote: string;
}

interface ParsedPolicy {
  clauseId: string;
  title: string;
  severity: string;
  remediation: string;
}

interface ParsedNotice {
  isTemplate: boolean;
  sellerId?: string;
  location?: string;
  riskStatus?: string;
  policyIds: string[];
  metrics: ParsedMetric[];
  drivers: string[];
  assessment: string;
  evidence: ParsedEvidence[];
  policies: ParsedPolicy[];
  governance: string;
}

function cleanValue(raw: string): string {
  return raw.replace(/`/g, "").trim();
}

function titleCaseLocation(loc: string): string {
  return loc
    .split(",")
    .map((part, idx) => {
      const t = part.trim();
      if (idx === 1 && t.length <= 3) return t.toUpperCase();
      return t
        .split(/\s+/)
        .map((w) => (w ? w[0].toUpperCase() + w.slice(1).toLowerCase() : w))
        .join(" ");
    })
    .join(", ");
}

function formatDriverLabel(raw: string): string {
  const m = raw.trim().match(/^([a-z0-9_]+)\s*(\(\d+\))?$/i);
  if (!m) return raw.trim();
  return `${fmtLabel(m[1])}${m[2] ? ` ${m[2]}` : ""}`;
}

function parseOfficialNotice(body: string): ParsedNotice {
  const normalized = (body || "").replace(/\r\n/g, "\n").trim();
  if (
    !normalized.includes("1. PERFORMANCE SUMMARY") &&
    !normalized.includes("OFFICIAL SELLER IMPROVEMENT NOTICE")
  ) {
    return {
      isTemplate: false,
      policyIds: [],
      metrics: [],
      drivers: [],
      assessment: "",
      evidence: [],
      policies: [],
      governance: "",
    };
  }

  const lines = normalized.split("\n");
  let sellerId = "";
  let location = "";
  let riskStatus = "";
  let policyIds: string[] = [];

  for (const line of lines) {
    if (/^1\.\s+PERFORMANCE SUMMARY/i.test(line.trim())) break;
    const m = line.match(/^([^:]+?)\s*:\s*(.+)$/);
    if (!m) continue;
    const key = m[1].trim().toLowerCase();
    const val = cleanValue(m[2]);
    if (key === "seller id") sellerId = val;
    else if (key === "location") location = val;
    else if (key === "risk classification") riskStatus = val;
    else if (key === "policy reference") {
      policyIds = val
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
    }
  }

  const extractSection = (startNum: number, nextNum?: number): string => {
    const startRe = new RegExp(`^${startNum}\\.\\s+[^\\n]*$`, "m");
    const startMatch = normalized.match(startRe);
    if (!startMatch || startMatch.index === undefined) return "";
    const afterStart = startMatch.index + startMatch[0].length;
    let endIdx = normalized.length;
    if (nextNum !== undefined) {
      const nextRe = new RegExp(`^${nextNum}\\.\\s+[^\\n]*$`, "m");
      const nextMatch = normalized.slice(afterStart).match(nextRe);
      if (nextMatch && nextMatch.index !== undefined) {
        endIdx = afterStart + nextMatch.index;
      }
    }
    return normalized
      .slice(afterStart, endIdx)
      .replace(/^-{5,}\s*$/gm, "")
      .trim();
  };

  // Section 1: Performance summary
  const sec1 = extractSection(1, 2);
  const metrics: ParsedMetric[] = [];
  let drivers: string[] = [];
  let currentLine = "";

  const sec1Lines = sec1
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  const mergedSec1: string[] = [];
  for (const l of sec1Lines) {
    if (l.startsWith("-")) {
      if (currentLine) mergedSec1.push(currentLine);
      currentLine = l.replace(/^-\s*/, "");
    } else if (currentLine) {
      currentLine += ` ${l}`;
    } else {
      mergedSec1.push(l);
    }
  }
  if (currentLine) mergedSec1.push(currentLine);

  for (const entry of mergedSec1) {
    const m = entry.match(/^([^:]+?)\s*:\s*(.+)$/);
    if (!m) continue;
    const label = m[1].trim();
    const val = cleanValue(m[2]);
    if (label.toLowerCase().includes("primary complaint drivers")) {
      drivers = val
        .split(",")
        .map((d) => formatDriverLabel(d))
        .filter(Boolean);
    } else {
      metrics.push({ label, value: val });
    }
  }

  // Section 2: Executive assessment
  const assessment = extractSection(2, 3)
    .replace(/`/g, "")
    .replace(/\n+/g, " ")
    .trim();

  // Section 3: Supporting customer review evidence
  const sec3 = extractSection(3, 4);
  const evidence: ParsedEvidence[] = [];
  for (const raw of sec3.split("\n")) {
    const trimmed = raw.trim();
    if (!trimmed.startsWith("-")) continue;
    const em = trimmed.match(
      /^-\s*Review\s+`?([^`\s]+)`?\s*\(([^)]+)\):\s*"?(.+?)"?\s*$/i
    );
    if (em) {
      evidence.push({
        reviewId: em[1],
        meta: em[2].trim(),
        quote: em[3].trim(),
      });
    } else {
      evidence.push({
        reviewId: "",
        meta: "",
        quote: trimmed.replace(/^-\s*/, "").replace(/`/g, ""),
      });
    }
  }

  // Section 4: Applicable seller standards
  const sec4 = extractSection(4, 5);
  const policies: ParsedPolicy[] = [];
  for (const raw of sec4.split("\n")) {
    const trimmed = raw.trim();
    if (!trimmed.startsWith("-")) continue;
    const pm = trimmed.match(
      /^-\s*\[([^\]]+)\]\s*([^(]+?)\s*(?:\(severity:\s*([^)]+)\))?:\s*(.+)$/i
    );
    if (pm) {
      policies.push({
        clauseId: pm[1].trim(),
        title: pm[2].trim(),
        severity: (pm[3] || "").trim(),
        remediation: pm[4].trim(),
      });
    } else {
      policies.push({
        clauseId: "POL",
        title: "",
        severity: "",
        remediation: trimmed.replace(/^-\s*/, ""),
      });
    }
  }

  // Section 5: Governance
  const governance = extractSection(5)
    .replace(/\n+/g, " ")
    .trim();

  return {
    isTemplate: true,
    sellerId,
    location,
    riskStatus,
    policyIds,
    metrics,
    drivers,
    assessment,
    evidence,
    policies,
    governance,
  };
}

export function NoticeLetter({
  body,
  noticeId,
  sellerId,
  status,
}: NoticeLetterProps) {
  const [showRaw, setShowRaw] = useState(false);
  const [copied, setCopied] = useState(false);

  const parsed = useMemo(() => parseOfficialNotice(body), [body]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(body);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      /* ignore clipboard refusal */
    }
  };

  const displaySeller = parsed.sellerId || sellerId;
  const risk = parsed.riskStatus || "";
  const isAttention = risk === "attention_required";

  return (
    <div className="letter-sheet">
      <div className="notice-letter-meta">
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 10,
            minWidth: 0,
            flexWrap: "wrap",
          }}
        >
          <span className="mono" style={{ fontSize: "var(--text-sm)", fontWeight: 500 }}>
            Notice #{noticeId}
          </span>
          <span
            className="mono"
            style={{
              fontSize: "var(--text-xs)",
              color: "var(--ink-muted)",
              overflow: "hidden",
              textOverflow: "ellipsis",
            }}
          >
            {displaySeller}
          </span>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
          {parsed.isTemplate ? (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => setShowRaw((v) => !v)}
            >
              {showRaw ? "Formatted" : "View raw"}
            </button>
          ) : null}
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={handleCopy}
            aria-label="Copy notice text"
          >
            {copied ? (
              <>
                <Check size={13} aria-hidden="true" />
                <span>Copied</span>
              </>
            ) : (
              <>
                <Copy size={13} aria-hidden="true" />
                <span>Copy</span>
              </>
            )}
          </button>
          <span className={`status-chip ${status}`}>{fmtLabel(status)}</span>
        </div>
      </div>

      {!parsed.isTemplate || showRaw ? (
        <pre className="letter-raw">{body}</pre>
      ) : (
        <>
          <header className="letter-head">
            <h2 className="letter-title">Official Seller Improvement Notice</h2>
            <p className="letter-subtitle">
              {status === "issued"
                ? "Approved and issued by Category Manager"
                : status === "rejected"
                ? "Rejected by Category Manager — not issued"
                : "Pending Category Manager approval (draft only, not yet issued)"}
            </p>
          </header>

          <dl className="letter-meta-grid">
            <div>
              <dt>Seller ID</dt>
              <dd className="mono">{displaySeller}</dd>
            </div>
            <div>
              <dt>Location</dt>
              <dd>
                {parsed.location ? titleCaseLocation(parsed.location) : "—"}
              </dd>
            </div>
            <div>
              <dt>Risk classification</dt>
              <dd>
                <span className="letter-risk-val">
                  <span
                    className={`status-dot ${
                      isAttention
                        ? "attention"
                        : risk === "normal"
                        ? "resolved"
                        : "muted"
                    }`}
                    aria-hidden="true"
                  />
                  {risk ? fmtLabel(risk) : "—"}
                </span>
              </dd>
            </div>
            <div>
              <dt>Policy reference</dt>
              <dd className="letter-policy-chips">
                {parsed.policyIds.length > 0 ? (
                  parsed.policyIds.map((pid) => (
                    <span key={pid} className="letter-clause-tag mono">
                      {pid}
                    </span>
                  ))
                ) : (
                  <span>—</span>
                )}
              </dd>
            </div>
          </dl>

          {parsed.metrics.length > 0 || parsed.drivers.length > 0 ? (
            <section className="letter-section">
              <h3 className="letter-section-title">Performance summary</h3>
              <dl className="letter-kv-list">
                {parsed.metrics.map((m) => (
                  <div key={m.label} className="letter-kv-item">
                    <dt>{m.label}</dt>
                    <dd className="mono">{m.value}</dd>
                  </div>
                ))}
              </dl>
              {parsed.drivers.length > 0 ? (
                <div className="letter-drivers">
                  <span className="letter-drivers-label">
                    Primary complaint drivers
                  </span>
                  <div className="letter-drivers-list">
                    {parsed.drivers.map((d) => (
                      <span key={d} className="letter-driver-tag">
                        {d}
                      </span>
                    ))}
                  </div>
                </div>
              ) : null}
            </section>
          ) : null}

          {parsed.assessment ? (
            <section className="letter-section">
              <h3 className="letter-section-title">
                Executive assessment & root-cause diagnosis
              </h3>
              <p className="letter-prose">{parsed.assessment}</p>
            </section>
          ) : null}

          {parsed.evidence.length > 0 ? (
            <section className="letter-section">
              <h3 className="letter-section-title">
                Supporting customer review evidence
              </h3>
              <div className="letter-quotes">
                {parsed.evidence.map((ev, i) => (
                  <blockquote key={`${ev.reviewId}-${i}`} className="letter-quote">
                    <p className="letter-quote-text">“{ev.quote}”</p>
                    {(ev.reviewId || ev.meta) ? (
                      <footer className="letter-quote-meta">
                        {ev.reviewId ? (
                          <span className="mono">{ev.reviewId}</span>
                        ) : null}
                        {ev.meta ? <span>{ev.meta}</span> : null}
                      </footer>
                    ) : null}
                  </blockquote>
                ))}
              </div>
            </section>
          ) : null}

          {parsed.policies.length > 0 ? (
            <section className="letter-section">
              <h3 className="letter-section-title">
                Applicable seller standards & corrective actions
              </h3>
              <div className="letter-policies">
                {parsed.policies.map((p, i) => (
                  <div key={`${p.clauseId}-${i}`} className="letter-policy-row">
                    <div className="letter-policy-head">
                      <span className="letter-clause-tag mono">
                        {p.clauseId}
                      </span>
                      {p.title ? (
                        <strong className="letter-policy-title">{p.title}</strong>
                      ) : null}
                      {p.severity ? (
                        <span className="letter-policy-severity">
                          {fmtLabel(p.severity)}
                        </span>
                      ) : null}
                    </div>
                    <p className="letter-policy-desc">{p.remediation}</p>
                  </div>
                ))}
              </div>
            </section>
          ) : null}

          {parsed.governance ? (
            <footer className="letter-governance">{parsed.governance}</footer>
          ) : null}
        </>
      )}
    </div>
  );
}
