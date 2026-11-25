import { useMemo, useState, type ReactNode } from "react";

// A compact table for long lists (backtest trades, signal history): click a heading to sort, type to search,
// a page at a time so thousands of rows stay quick.

export interface Column<T> {
  key: keyof T & string;
  label: string;
  num?: boolean;
  title?: string;
  render?: (row: T) => ReactNode;
}

interface Props<T> {
  rows: T[];
  columns: Column<T>[];
  pageSize?: number;
  placeholder?: string;
  extra?: ReactNode;                     // more filter controls, shown beside the search box
  rowClass?: (row: T) => string | undefined;
  empty?: string;
}

export function RowsTable<T extends Record<string, unknown>>({ rows, columns, pageSize = 25, placeholder = "Search…",
                                                               extra, rowClass, empty = "Nothing to show." }: Props<T>) {
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ key: string; desc: boolean }>({ key: columns[0].key, desc: true });
  const [page, setPage] = useState(0);

  const shown = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    const hit = words.length
      ? rows.filter((r) => { const text = columns.map((c) => String(r[c.key] ?? "")).join(" ").toLowerCase();
                             return words.every((w) => text.includes(w)); })
      : rows;
    const dir = sort.desc ? -1 : 1;
    return [...hit].sort((a, b) => {
      const x = a[sort.key], y = b[sort.key];
      if (x == null && y == null) return 0;
      if (x == null) return 1;                                // blanks last either way
      if (y == null) return -1;
      return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y))) * dir;
    });
  }, [rows, columns, q, sort]);

  const pages = Math.max(1, Math.ceil(shown.length / pageSize));
  const at = Math.min(page, pages - 1);
  const head = (c: Column<T>) => {
    const on = sort.key === c.key;
    return (
      <th key={c.key} className={c.num ? "num" : undefined} title={c.title}
          aria-sort={on ? (sort.desc ? "descending" : "ascending") : "none"}>
        <button className="th-sort" onClick={() => { setSort({ key: c.key, desc: on ? !sort.desc : true }); setPage(0); }}>
          {c.label}{on ? (sort.desc ? " ▾" : " ▴") : ""}</button>
      </th>
    );
  };
  return (
    <div className="rows-table">
      <div className="rows-tools">
        <input type="search" value={q} placeholder={placeholder} onChange={(e) => { setQ(e.target.value); setPage(0); }} />
        {extra}
        <span className="muted small">{shown.length.toLocaleString()} of {rows.length.toLocaleString()}</span>
      </div>
      {shown.length === 0 ? <p className="muted small">{empty}</p> : (
        <div className="table-wrap">
          <table className="table small">
            <thead><tr>{columns.map(head)}</tr></thead>
            <tbody>
              {shown.slice(at * pageSize, (at + 1) * pageSize).map((r, i) => (
                <tr key={i} className={rowClass?.(r)}>
                  {columns.map((c) => <td key={c.key} className={c.num ? "num" : undefined}>
                    {c.render ? c.render(r) : String(r[c.key] ?? "–")}</td>)}
                </tr>))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <div className="rows-pager small">
          <button className="link" disabled={at === 0} onClick={() => setPage(at - 1)}>‹ Newer</button>
          <span className="muted">page {at + 1} of {pages}</span>
          <button className="link" disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>Older ›</button>
        </div>
      )}
    </div>
  );
}
