import { useRef, useState, type KeyboardEvent } from "react";
import { ChevronDown, ChevronRight, Send, SlidersHorizontal, X } from "lucide-react";
import { apiFetch } from "../api/client";
import { EvidenceChip } from "../components/EvidenceChip";

interface CitationItem {
  source_type: string;
  source_id: string;
  seller_id?: string | null;
  category_name?: string | null;
  main_cause?: string | null;
  specific_issue?: string | null;
  score: number;
  snippet: string;
}

interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  grounded?: boolean;
  citations?: CitationItem[];
  traceSteps?: string[];
  errorRetryQuestion?: string;
}

interface ChatFilters {
  seller_id: string;
  category_name: string;
  source_type: "" | "review" | "policy";
  main_cause: string;
}

const STARTER_QUESTIONS = [
  "Why are furniture orders rated poorly?",
  "What standard applies to late shipping?",
  "What policy covers inadequate packaging by sellers?",
  "Which issues drive the most low ratings?",
];

function extractTraceSteps(kgContext: unknown): string[] {
  if (!kgContext || typeof kgContext !== "object") return [];
  const rec = kgContext as Record<string, unknown>;
  const steps: string[] = [];
  for (const [k, v] of Object.entries(rec)) {
    if (v === null || v === undefined || v === "") continue;
    if (Array.isArray(v) && v.length === 0) continue;
    if (Array.isArray(v)) {
      steps.push(`${k}: ${v.length} linked item${v.length === 1 ? "" : "s"}`);
    } else if (typeof v === "object") {
      steps.push(`${k}: context attached`);
    } else {
      steps.push(`${k}: ${String(v)}`);
    }
  }
  return steps;
}

export function ChatPage() {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [railOpen, setRailOpen] = useState(false);
  const [expandedTrace, setExpandedTrace] = useState<Record<string, boolean>>({});
  const [filters, setFilters] = useState<ChatFilters>({
    seller_id: "",
    category_name: "",
    source_type: "",
    main_cause: "",
  });

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const sendQuestion = async (raw: string) => {
    const q = raw.trim();
    if (!q || loading) return;

    const userId = `u-${Date.now()}`;
    setQuestion("");
    if (textareaRef.current) textareaRef.current.style.height = "40px";
    setTurns((prev) => [...prev, { id: userId, role: "user", content: q }]);
    setLoading(true);

    requestAnimationFrame(() => {
      scrollRef.current?.scrollTo({
        top: scrollRef.current.scrollHeight,
        behavior: "smooth",
      });
    });

    try {
      const payload: Record<string, unknown> = {
        question: q,
        top_k: 5,
        use_llm: true,
      };
      if (filters.seller_id.trim()) payload.seller_id = filters.seller_id.trim();
      if (filters.category_name.trim())
        payload.category_name = filters.category_name.trim();
      if (filters.source_type) payload.source_type = filters.source_type;
      if (filters.main_cause) payload.main_cause = filters.main_cause;

      const res = await apiFetch<{
        answer: string;
        grounded: boolean;
        citations: CitationItem[];
        kg_context?: Record<string, unknown> | null;
      }>("/chat", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      const assistantTurn: ChatTurn = {
        id: `a-${Date.now()}`,
        role: "assistant",
        content: res.answer,
        grounded: res.grounded,
        citations: res.citations || [],
        traceSteps: extractTraceSteps(res.kg_context),
      };
      setTurns((prev) => [...prev, assistantTurn]);
    } catch {
      setTurns((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          content: "Couldn't reach the evidence index.",
          errorRetryQuestion: q,
        },
      ]);
    } finally {
      setLoading(false);
      requestAnimationFrame(() => {
        scrollRef.current?.scrollTo({
          top: scrollRef.current.scrollHeight,
          behavior: "smooth",
        });
      });
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendQuestion(question);
    }
  };

  const activeFilterCount = Object.values(filters).filter(Boolean).length;

  return (
    <div className="chat-shell">
      <div className="chat-main">
        <div className="chat-scroll" ref={scrollRef}>
          <div className="chat-column">
            {turns.length === 0 ? (
              <div className="chat-empty">
                <h2 className="chat-empty-title">
                  Search reviews and seller policy with citations
                </h2>
                <p className="chat-empty-desc">
                  Every answer links directly to translated customer reviews or
                  policy clauses. Questions outside the corpus are flagged
                  explicitly.
                </p>
                <div className="starter-grid">
                  {STARTER_QUESTIONS.map((sq) => (
                    <button
                      key={sq}
                      type="button"
                      className="starter-chip"
                      onClick={() => sendQuestion(sq)}
                    >
                      {sq}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="chat-turns">
                {turns.map((turn) => {
                  if (turn.role === "user") {
                    return (
                      <div key={turn.id} className="chat-turn-user">
                        {turn.content}
                      </div>
                    );
                  }

                  const isError = Boolean(turn.errorRetryQuestion);
                  const isUnanswerable =
                    !isError &&
                    turn.grounded === false &&
                    (!turn.citations || turn.citations.length === 0);
                  const traceOpen = Boolean(expandedTrace[turn.id]);

                  return (
                    <div
                      key={turn.id}
                      className={`chat-turn-assistant${
                        isUnanswerable || isError ? " unanswerable" : ""
                      }`}
                    >
                      <div className="chat-answer-text">{turn.content}</div>

                      {isError && turn.errorRetryQuestion ? (
                        <div style={{ marginTop: 8 }}>
                          <button
                            type="button"
                            className="text-action"
                            onClick={() =>
                              sendQuestion(turn.errorRetryQuestion!)
                            }
                          >
                            Retry
                          </button>
                        </div>
                      ) : (
                        <>
                          {turn.grounded !== undefined ? (
                            <div className="chat-meta-row">
                              <span
                                className={`grounded-label ${
                                  turn.grounded ? "yes" : "no"
                                }`}
                              >
                                {turn.grounded
                                  ? "Grounded"
                                  : "Ungrounded — verify"}
                              </span>
                            </div>
                          ) : null}

                          {turn.citations && turn.citations.length > 0 ? (
                            <div className="citation-strip" aria-label="Citations">
                              {turn.citations.map((c, idx) => (
                                <EvidenceChip
                                  key={`${turn.id}-${c.source_id}-${idx}`}
                                  sourceType={c.source_type}
                                  sourceId={c.source_id}
                                  snippet={c.snippet}
                                  score={c.score}
                                  metaLabel={[
                                    c.category_name,
                                    c.main_cause,
                                    c.specific_issue,
                                  ]
                                    .filter(Boolean)
                                    .join(" — ")}
                                  pinIn
                                  animationDelayMs={idx * 75}
                                />
                              ))}
                            </div>
                          ) : null}

                          {turn.traceSteps && turn.traceSteps.length > 0 ? (
                            <div style={{ marginTop: 8 }}>
                              <button
                                type="button"
                                className="disclosure-toggle"
                                aria-expanded={traceOpen}
                                onClick={() =>
                                  setExpandedTrace((prev) => ({
                                    ...prev,
                                    [turn.id]: !prev[turn.id],
                                  }))
                                }
                              >
                                {traceOpen ? (
                                  <ChevronDown size={13} aria-hidden="true" />
                                ) : (
                                  <ChevronRight size={13} aria-hidden="true" />
                                )}
                                <span>How this was found</span>
                              </button>
                              {traceOpen ? (
                                <ol className="trace-list">
                                  {turn.traceSteps.map((st, idx) => (
                                    <li key={idx} className="trace-item">
                                      <span className="mono" style={{ color: "var(--ink-subtle)" }}>
                                        {String(idx + 1).padStart(2, "0")}
                                      </span>
                                      <span>{st}</span>
                                      <span />
                                    </li>
                                  ))}
                                </ol>
                              ) : null}
                            </div>
                          ) : null}
                        </>
                      )}
                    </div>
                  );
                })}

                {loading ? (
                  <div className="chat-turn-assistant">
                    <div className="thinking-dots" aria-live="polite">
                      Thinking
                      <span />
                      <span />
                      <span />
                    </div>
                  </div>
                ) : null}
              </div>
            )}
          </div>
        </div>

        <form
          className="chat-input-bar"
          onSubmit={(e) => {
            e.preventDefault();
            sendQuestion(question);
          }}
        >
          <div className="chat-input-inner">
            <textarea
              ref={textareaRef}
              rows={1}
              className="chat-textarea"
              placeholder="Ask about reviews, delays, or policy clauses…"
              aria-label="Ask a question"
              value={question}
              disabled={loading}
              onKeyDown={handleKeyDown}
              onChange={(e) => {
                setQuestion(e.target.value);
                e.target.style.height = "40px";
                e.target.style.height = `${Math.min(120, e.target.scrollHeight)}px`;
              }}
            />
            <button
              type="button"
              className="btn"
              style={{ height: 40, padding: "0 11px" }}
              onClick={() => setRailOpen((v) => !v)}
              aria-label="Toggle context filters"
              aria-expanded={railOpen}
            >
              <SlidersHorizontal size={15} aria-hidden="true" />
              {activeFilterCount > 0 ? (
                <span className="mono">{activeFilterCount}</span>
              ) : null}
            </button>
            <button
              type="submit"
              className="btn btn-ink"
              style={{ height: 40 }}
              disabled={loading || !question.trim()}
              aria-label="Send question"
            >
              <Send size={15} aria-hidden="true" />
              <span>Send</span>
            </button>
          </div>
        </form>
      </div>

      {railOpen ? (
        <>
          <div
            className="chat-rail-backdrop"
            onClick={() => setRailOpen(false)}
            aria-hidden="true"
          />
          <aside className="chat-rail" aria-label="Context filters">
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
              }}
            >
              <h2 style={{ fontSize: "var(--text-base)", fontWeight: 600 }}>
                Context filters
              </h2>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setRailOpen(false)}
                aria-label="Close filters"
              >
                <X size={15} aria-hidden="true" />
              </button>
            </div>

            <div>
              <label className="field-label" htmlFor="filter-seller">
                Seller ID
              </label>
              <input
                id="filter-seller"
                className="input mono"
                placeholder="Optional seller_id"
                value={filters.seller_id}
                onChange={(e) =>
                  setFilters((f) => ({ ...f, seller_id: e.target.value }))
                }
              />
            </div>

            <div>
              <label className="field-label" htmlFor="filter-category">
                Category
              </label>
              <input
                id="filter-category"
                className="input"
                placeholder="e.g. furniture_decor"
                value={filters.category_name}
                onChange={(e) =>
                  setFilters((f) => ({ ...f, category_name: e.target.value }))
                }
              />
            </div>

            <div>
              <label className="field-label" htmlFor="filter-source">
                Source type
              </label>
              <select
                id="filter-source"
                className="select"
                value={filters.source_type}
                onChange={(e) =>
                  setFilters((f) => ({
                    ...f,
                    source_type: e.target.value as ChatFilters["source_type"],
                  }))
                }
              >
                <option value="">Reviews and policy</option>
                <option value="review">Reviews only</option>
                <option value="policy">Policy only</option>
              </select>
            </div>

            <div>
              <label className="field-label" htmlFor="filter-cause">
                Main cause
              </label>
              <select
                id="filter-cause"
                className="select"
                value={filters.main_cause}
                onChange={(e) =>
                  setFilters((f) => ({ ...f, main_cause: e.target.value }))
                }
              >
                <option value="">All causes</option>
                <option value="logistics">Logistics</option>
                <option value="product_quality">Product quality</option>
                <option value="seller_behavior">Seller behavior</option>
              </select>
            </div>

            {activeFilterCount > 0 ? (
              <button
                type="button"
                className="text-action"
                style={{ alignSelf: "flex-start" }}
                onClick={() =>
                  setFilters({
                    seller_id: "",
                    category_name: "",
                    source_type: "",
                    main_cause: "",
                  })
                }
              >
                Clear filters
              </button>
            ) : null}
          </aside>
        </>
      ) : null}
    </div>
  );
}
