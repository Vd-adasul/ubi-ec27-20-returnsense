import { useState } from "react";
import { BookOpen, MessageSquareQuote } from "lucide-react";

export interface EvidenceChipProps {
  id?: string;
  sourceType?: string;
  sourceId: string;
  snippet: string;
  score?: number | null;
  metaLabel?: string;
  highlighted?: boolean;
  pinIn?: boolean;
  animationDelayMs?: number;
}

function formatScorePct(score?: number | null): string | null {
  if (score === null || score === undefined || Number.isNaN(score)) return null;
  if (score <= 1) return `${Math.round(score * 100)}%`;
  if (score <= 5) return `${Math.round((score / 5) * 100)}%`;
  return `${Math.min(100, Math.round(score))}%`;
}

/**
 * Shared evidence chip component used identically across Seller Drill-down,
 * Evidence Chat, and Notice Approval screens.
 */
export function EvidenceChip({
  id,
  sourceType = "review",
  sourceId,
  snippet,
  score,
  metaLabel,
  highlighted = false,
  pinIn = false,
  animationDelayMs = 0,
}: EvidenceChipProps) {
  const [expanded, setExpanded] = useState(false);
  const isPolicy = sourceType.toLowerCase().includes("policy");
  const scorePct = formatScorePct(score);

  return (
    <button
      id={id}
      type="button"
      className={`evidence-chip${expanded ? " expanded" : ""}${
        highlighted ? " highlighted" : ""
      }${pinIn ? " pin-in" : ""}`}
      style={pinIn ? { animationDelay: `${animationDelayMs}ms` } : undefined}
      onClick={() => setExpanded((v) => !v)}
      aria-expanded={expanded}
    >
      <div className="evidence-chip-head">
        <span className="evidence-chip-source">
          {isPolicy ? (
            <BookOpen size={13} aria-hidden="true" />
          ) : (
            <MessageSquareQuote size={13} aria-hidden="true" />
          )}
          <span className="evidence-chip-id" title={sourceId}>
            {sourceId}
          </span>
        </span>
        {scorePct !== null ? (
          <span className="evidence-chip-score">{scorePct}</span>
        ) : null}
      </div>

      <div className="evidence-chip-snippet">
        {snippet || "No excerpt recorded."}
      </div>

      {expanded && metaLabel ? (
        <div className="evidence-chip-meta">{metaLabel}</div>
      ) : null}
    </button>
  );
}
