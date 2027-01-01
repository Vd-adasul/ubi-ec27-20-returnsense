import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { apiFetch } from "../api/client";

export interface QualityCheck {
  run_id?: string;
  check_name: string;
  source_table: string;
  checked_records: number;
  failed_records: number;
  status: string;
  details?: string | null;
  checked_at?: string | null;
}

interface QualityContextValue {
  checks: QualityCheck[];
  loading: boolean;
  error: string | null;
  passedCount: number;
  totalCount: number;
  healthState: "resolved" | "attention" | "muted";
  stripOpen: boolean;
  setStripOpen: (open: boolean) => void;
  toggleStrip: () => void;
  refresh: () => void;
}

const QualityContext = createContext<QualityContextValue | null>(null);

export function QualityProvider({ children }: { children: ReactNode }) {
  const [checks, setChecks] = useState<QualityCheck[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [stripOpen, setStripOpen] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    setError(null);
    apiFetch<{ items: QualityCheck[] }>("/metrics/quality?limit=25")
      .then((res) => {
        setChecks(res.items || []);
      })
      .catch(() => {
        setError("Couldn't load data quality checks");
      })
      .finally(() => {
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const totalCount = checks.length;
  const passedCount = checks.filter(
    (c) => String(c.status).toUpperCase() === "PASS"
  ).length;
  const failedCount = totalCount - passedCount;

  const healthState: "resolved" | "attention" | "muted" = error
    ? "attention"
    : totalCount === 0
    ? "muted"
    : failedCount > 0
    ? "attention"
    : "resolved";

  const toggleStrip = useCallback(() => setStripOpen((v) => !v), []);

  return (
    <QualityContext.Provider
      value={{
        checks,
        loading,
        error,
        passedCount,
        totalCount,
        healthState,
        stripOpen,
        setStripOpen,
        toggleStrip,
        refresh: load,
      }}
    >
      {children}
    </QualityContext.Provider>
  );
}

export function useQuality(): QualityContextValue {
  const ctx = useContext(QualityContext);
  if (!ctx) throw new Error("useQuality must be used inside QualityProvider");
  return ctx;
}
