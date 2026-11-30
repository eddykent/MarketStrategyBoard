// Names for the instruments that aren't currency pairs (step 1 of stocks, 2026-11-30; markets.py OTHERS).
const NAMES: Record<string, string> = {
  SPX500: "S&P 500", NAS100: "Nasdaq 100", US30: "Dow 30", UK100: "FTSE 100", DE30: "DAX 40", JP225: "Nikkei 225",
  AU200: "ASX 200", XAUUSD: "Gold", XAGUSD: "Silver", BCOUSD: "Brent", WTIUSD: "WTI",
};

export const isPair = (sym: string) => !(sym in NAMES) && /^[A-Z]{6}$/.test(sym);

/** "EUR/USD" for a pair, "S&P 500" for an index. */
export const label = (sym: string) => NAMES[sym] ?? (isPair(sym) ? `${sym.slice(0, 3)}/${sym.slice(3)}` : sym);

/** "pips" for a pair, "points" for everything else. */
export const unit = (sym: string) => (isPair(sym) ? "pips" : "points");
