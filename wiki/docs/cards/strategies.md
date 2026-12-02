# Strategies: make, edit and switch on strategies

Opened from **Strategies** in the top bar. On the left are your strategies (built-in ones first); on the right, the
one you picked.

A strategy has three parts:

- **Triggers**: what makes a signal (*RSI(14) crosses below 30*). Any one trigger is enough, unless you say all must
  fire together.
- **Filters**: what must also be true (*close above EMA(200) on the daily*). All of them must hold.
- **Exits**: where the stop and the target go, and optionally an early exit signal.

## Make a strategy

1. Click **+ New strategy** and give it a **Name** (the **Id** follows). Add a line in **About** so you remember the idea.
2. Under **Triggers**, click **+ add a trigger** and build it in the [condition editor](condition-editor.md). Give it
   a short name in **Called** (*RSI dip*) and one for sells (*RSI dip (sell)*).
3. Say whether it's **Written for** buys or sells: the board mirrors it for the other side automatically (*crosses
   below 30* for buys becomes *crosses above 70* for sells).
4. Pick its **Type**: **reversal** (price should turn) or **momentum** (price should carry on). The currency strength
   check reads the signal differently for each.
5. Add **Filters** with **+ add a filter**. Each has an **on** timeframe: *the signal's own timeframe*, *one timeframe
   up*, *two timeframes up*, or a fixed one (15 minutes … weekly). Other timeframes only ever use closed candles.
6. Set the **Exits**: the stop and target in **ATR**, **pips**, an **indicator** (for example a moving average), or for
   the target **x the stop** (2 = twice the risk). Optionally add an **Exit signal**.
7. Choose a **Stop mode**: how the stop behaves around the daily rollover and news releases (15m and 1h only).
8. **Save**. Tick **Run live** to log its signals and give it a track record.

!!! tip "Several triggers"
    With more than one trigger you choose **any one trigger fires (OR)** or **all triggers fire together (AND)**, and
    for AND how close together they must be (**within** *n* **candles**; 0 = the same candle).

## The other buttons

| Button | What it does |
|---|---|
| **Import** | Load a strategy from a `.json` file (someone else's, or one you exported). |
| **Export** | Save this strategy as a `.json` file. |
| **Delete** | Remove it (you're asked first). |
| **Duplicate to edit** | Built-in strategies can't be changed: make your own copy and edit that. |
| **Find strategies…** | The [strategy finder](strategy-finder.md) (Backtest add-on). |

Below the form, the Backtest add-on adds [Backtest, Tune and Stop modes](backtest-and-tuning.md).

!!! warning "Test before you trust"
    A strategy that reads well can still lose money after the spread. Backtest it, and read
    [Find strategies, and check they're not luck](../guides/finding-strategies.md) before switching it on.
