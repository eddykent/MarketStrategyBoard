# Signal pop-up: is this signal worth a trade?

Click any signal in the list and its pop-up opens: the chart around it, what happened, which filters agreed, and a
ready-made plan with the stop, the target and the size.

## What's in it

| Section | What it tells you |
|---|---|
| **Chart** | The candles around the signal, with the strategy's indicators and the pattern drawn on it. |
| **What happened** | The trigger in plain words, for example *RSI(14) crossed below 30*. |
| **Filters** | Each filter and whether it passed. The note beside the heading sums up the verdict. A filter whose data wasn't available then (Market Mood Board not running) is *shown, not counted*. |
| **Strength verdict** | Whether currency strength backs the signal's direction on its timeframe and the next one up. |
| **Plan** | **Stop**, **Target**, **Reward : risk**, and with your account settings the **Size**, the money **At risk** and what you'd make **If target** is hit. |
| **Track record** | How this strategy's signals have gone in the past (Backtest add-on): see below. |
| **Pattern quality** | For pattern signals: how clean the pattern is, and how it ranks against every pattern of the same type on the same timeframe (*higher than 82% of them*). |

## How to use it

1. Read **What happened** and look at the chart: does the signal make sense to you?
2. Check **Filters**: a signal where everything passed is the strategy working as designed.
3. Check the **Plan**: the stop and target come from the strategy's exits; the size from your risk setting.
4. Look at the **Track record** before trusting a strategy you haven't tested.
5. Close with **Close ✕** or press Esc.

## Track record (Backtest add-on)

The same strategy's past signals, scored with its own exits after the spread: how many **Won**, the number of
**Trades**, and the average result **Per trade** in units of the risk (1R = the amount at the stop). The first look at
a strategy takes a little while; after that it's instant, and after each refresh you see the last result straight away
while the new candles are added in the background (*from before the last refresh; updating…*).

**By pattern quality** splits the backtest into thirds by a quality measure: does a better-looking pattern do better?

!!! warning "The past is not a promise"
    A track record says how the rules did on the history. Markets change, and a good-looking record can be luck:
    see [Find strategies, and check they're not luck](../guides/finding-strategies.md).
