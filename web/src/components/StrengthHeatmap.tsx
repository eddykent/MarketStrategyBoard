import type { Method, Strength } from "../api";
import { heat, signed } from "../format";

interface Props {
  strength: Strength | null;
  focus: string | null;
  onFocus: (currency: string | null) => void;
  method: Method;
  onMethod: (m: Method) => void;
}

export function StrengthHeatmap({ strength, focus, onFocus, method, onMethod }: Props) {
  return (
    <section className="card">
      <div className="card-head">
        <h2>Currency strength</h2>
        <div className="segmented" role="group" aria-label="Strength method">
          {(["rsi", "stoch"] as Method[]).map((m) => (
            <button key={m} aria-pressed={method === m} onClick={() => onMethod(m)}>
              {m === "rsi" ? "RSI" : "Stochastic"}
            </button>
          ))}
        </div>
        <p className="muted small">
          −100 weak · +100 strong ({strength?.method === "stoch" ? "Stochastic" : "RSI"}). Click a currency to
          filter signals.
        </p>
      </div>
      {!strength || strength.rows.length === 0 ? (
        <p className="empty">No strength data yet.</p>
      ) : (
        <table className="heatmap">
          <thead>
            <tr>
              <th scope="col" />
              {strength.timeframes.map((tf) => (
                <th key={tf} scope="col">{tf}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {strength.rows.map((row) => (
              <tr
                key={row.currency}
                className={focus === row.currency ? "focused" : focus ? "dimmed" : undefined}
                onClick={() => onFocus(focus === row.currency ? null : row.currency)}
              >
                <th scope="row">
                  <button className="link" aria-pressed={focus === row.currency}>{row.currency}</button>
                </th>
                {row.values.map((v, i) => (
                  <td key={strength.timeframes[i]} style={{ background: heat(v) }}
                      title={`${row.currency} ${strength.timeframes[i]}: ${signed(v, 1)}`}>
                    {signed(v)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="muted small note">The newest bar on each timeframe may still be forming.</p>
    </section>
  );
}
