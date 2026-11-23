import { useEffect, useState } from "react";
import { when } from "../format";

interface Forming {
  pattern: string;
  pair: string;
  timeframe: string;
  side: number;
  level: number | null;
  first_seen: string;
  known_time: string;
}

/** Patterns whose shape is known but which haven't confirmed yet (logged when first seen). */
export function FormingList({ version }: { version: string | null }) {
  const [rows, setRows] = useState<Forming[]>([]);

  useEffect(() => {
    if (!version) return;
    fetch("/api/forming?limit=200").then((r) => r.json())
      .then((d) => {
        // Only the ones seen recently: older ones have confirmed or failed since.
        const cutoff = Date.now() - 2 * 24 * 3600 * 1000;
        setRows((d.forming ?? []).filter((f: Forming) => Date.parse(f.first_seen) >= cutoff));
      })
      .catch(() => setRows([]));
  }, [version]);

  if (!rows.length) return null;
  return (
    <details className="forming">
      <summary className="small"><strong>Forming now ({rows.length})</strong>{" "}
        <span className="muted">shapes spotted but not confirmed yet, with when they were first seen</span></summary>
      <table className="signals compact-table">
        <thead><tr><th>First seen</th><th>Pair</th><th>TF</th><th>Pattern</th><th>Would be</th><th className="num">Must close through</th></tr></thead>
        <tbody>
          {rows.map((f) => (
            <tr key={`${f.pattern}|${f.pair}|${f.timeframe}|${f.known_time}`}>
              <td>{when(f.first_seen)}</td>
              <td className="pair">{f.pair.slice(0, 3)}/{f.pair.slice(3)}</td>
              <td>{f.timeframe}</td>
              <td>{f.pattern.replace(" (forming)", "")}</td>
              <td>{f.side > 0 ? <span className="side buy">BUY</span> : f.side < 0 ? <span className="side sell">SELL</span>
                                : <span className="muted">either way</span>}</td>
              <td className="num mono">{f.level == null ? "its lines" : +f.level.toPrecision(6)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
