# Top bar: is the data fresh?

The strip across the top tells you how fresh everything below it is, and holds the buttons for the pop-ups.

## What it shows

| Item | Meaning |
|---|---|
| **Data up to** | When the newest stored candle closed. Every card below uses data up to this moment. |
| **Last refresh** | When the board last downloaded and rescanned. Shows *refreshing…* while it works. |
| **Next scan** | A countdown to the next automatic scan, just after the next 15-minute candle closes. |
| **Instruments** | How many instruments are loaded (currency pairs, indices, metals, oil and shares). |

## The buttons

| Button | What it does |
|---|---|
| **Refresh now** | Download and rescan straight away instead of waiting for the countdown. |
| **Strategies** | Opens the [strategy editor](strategies.md) (and, with the Backtest add-on, the [finder](strategy-finder.md)). |
| **Data feeds** | Opens [Data feeds](data-feeds.md): where the data comes from and whether each feed works. |

!!! tip "When it says 'News is off'"
    News, positioning and macro filters come from Market Mood Board. If it isn't running, a banner says so and those
    filters are ignored (shown, not counted) until it's back. Start Market Mood Board and the banner goes on the next
    refresh.

## Good to know

- The board scans by itself after every 15-minute candle; you rarely need **Refresh now**.
- A refresh takes about a minute. The page keeps showing the previous results until the new ones are ready.
