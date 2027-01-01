import { useCallback, useEffect, useState } from "react";
import { Search } from "lucide-react";
import { apiFetch, fmtLabel, fmtNum } from "../api/client";
import { PanelError, SkeletonBlock } from "../components/PanelState";

interface ProductRow {
  product_id: string;
  category_name: string | null;
  item_count: number;
  order_count: number;
  total_product_value: number | null;
  total_freight_value: number | null;
  avg_product_price: number | null;
  avg_freight_per_item: number | null;
}

type ProductSort =
  | "item_count"
  | "order_count"
  | "total_product_value"
  | "avg_product_price";

const SORT_OPTIONS: { key: ProductSort; label: string }[] = [
  { key: "item_count", label: "Items sold" },
  { key: "order_count", label: "Orders" },
  { key: "total_product_value", label: "Total value" },
  { key: "avg_product_price", label: "Avg price" },
];

function fmtBrl(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return val.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function ProductsPage() {
  const [items, setItems] = useState<ProductRow[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [sortBy, setSortBy] = useState<ProductSort>("item_count");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const pageSize = 20;

  const load = useCallback(() => {
    setLoading(true);
    setError(false);
    const qs = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
      sort_by: sortBy,
    });
    if (search.trim()) qs.set("search", search.trim());
    if (category.trim()) qs.set("category", category.trim());

    apiFetch<{ total: number; items: ProductRow[] }>(
      `/metrics/products?${qs.toString()}`
    )
      .then((res) => {
        setItems(res.items || []);
        setTotal(res.total || 0);
      })
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, [page, sortBy, search, category]);

  useEffect(() => {
    load();
  }, [load]);

  const clearFilters = () => {
    setSearch("");
    setCategory("");
    setPage(1);
  };

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <section className="panel" aria-label="Product performance">
      <div className="table-toolbar">
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
          <div className="search-box">
            <Search size={14} aria-hidden="true" />
            <input
              type="search"
              className="input"
              placeholder="Search product ID or category…"
              aria-label="Search product ID or category"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>
          <input
            type="text"
            className="input"
            style={{ width: 180 }}
            placeholder="Exact category…"
            aria-label="Filter by exact category"
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setPage(1);
            }}
          />
        </div>

        <div className="sort-group" role="group" aria-label="Sort products">
          {SORT_OPTIONS.map((opt) => (
            <button
              key={opt.key}
              type="button"
              className={`sort-btn${sortBy === opt.key ? " active" : ""}`}
              onClick={() => {
                setSortBy(opt.key);
                setPage(1);
              }}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div style={{ padding: 16, display: "flex", flexDirection: "column", gap: 10 }}>
          {Array.from({ length: 8 }).map((_, i) => (
            <SkeletonBlock key={i} height={28} />
          ))}
        </div>
      ) : error ? (
        <div style={{ padding: 16 }}>
          <PanelError message="Couldn't load product metrics" onRetry={load} />
        </div>
      ) : items.length === 0 ? (
        <div
          style={{
            padding: "36px 16px",
            textAlign: "center",
            color: "var(--ink-muted)",
            fontSize: "var(--text-sm)",
          }}
        >
          <p style={{ marginBottom: 8 }}>No products match these filters</p>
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
                  <th>Product ID</th>
                  <th>Category</th>
                  <th>Items sold</th>
                  <th>Orders</th>
                  <th>Total value (BRL)</th>
                  <th>Avg price (BRL)</th>
                  <th>Avg freight (BRL)</th>
                </tr>
              </thead>
              <tbody>
                {items.map((p) => (
                  <tr key={p.product_id}>
                    <td className="mono" style={{ fontSize: "var(--text-xs)" }}>
                      {p.product_id.slice(0, 14)}
                    </td>
                    <td>{fmtLabel(p.category_name)}</td>
                    <td className="tabular">{fmtNum(p.item_count)}</td>
                    <td className="tabular">{fmtNum(p.order_count)}</td>
                    <td className="mono">{fmtBrl(p.total_product_value)}</td>
                    <td className="mono">{fmtBrl(p.avg_product_price)}</td>
                    <td className="mono">{fmtBrl(p.avg_freight_per_item)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mobile-category-list">
            {items.map((p) => (
              <div className="mobile-cat-card" key={p.product_id}>
                <div className="mono" style={{ fontSize: "var(--text-xs)", fontWeight: 500 }}>
                  {p.product_id.slice(0, 14)}
                </div>
                <div className="mobile-cat-kv">
                  <span>Category</span>
                  <span>{fmtLabel(p.category_name)}</span>
                </div>
                <div className="mobile-cat-kv">
                  <span>Items sold</span>
                  <span className="tabular">{fmtNum(p.item_count)}</span>
                </div>
                <div className="mobile-cat-kv">
                  <span>Total value (BRL)</span>
                  <span className="mono">{fmtBrl(p.total_product_value)}</span>
                </div>
                <div className="mobile-cat-kv">
                  <span>Avg price (BRL)</span>
                  <span className="mono">{fmtBrl(p.avg_product_price)}</span>
                </div>
              </div>
            ))}
          </div>

          <div className="table-footer">
            <span className="mono">
              Page {page} of {totalPages} ({fmtNum(total)} products)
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
  );
}
