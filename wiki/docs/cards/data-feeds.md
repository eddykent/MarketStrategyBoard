# Data feeds: is every feed working?

Opened from **Data feeds** in the top bar. It lists the data the board's filters use, where each comes from, and
whether it's arriving.

## How to read it

| Column | Meaning |
|---|---|
| **Filter** | The filter that uses this data, for example *NewsMood* or *COT*. |
| **Source** | Where it comes from: the price feed, or Market Mood Board (news, positioning, macro). |
| **Pairs now** | For how many instruments it has a value right now. |
| **Min / Median / Max** | The spread of its latest values across instruments: a quick sanity check. |

Click a feed to see its latest value per instrument and how much of the week it covers.

## How to use it

1. If a strategy's filter is always *shown, not counted*, open **Data feeds** and check its source.
2. A feed with no pairs usually means Market Mood Board isn't running, or hasn't collected that kind of data yet.
3. Start Market Mood Board and wait for its next collect; the feed fills in after the board's next refresh.

!!! tip "Missing data never blocks a signal"
    When outside data isn't available for a moment, its filter is ignored rather than failing the signal, and the
    pop-up tells you so.
