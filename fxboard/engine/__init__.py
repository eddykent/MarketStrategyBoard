"""Engine: pure numpy functions that turn candles into strength, indicators, patterns and signals.

Rules (see DESIGN.md):
  * Every function runs over a whole price history at once and returns a value per candle.
    The live scan reads the last value; a backtest uses all of them.
  * Never look ahead: the value at candle t may only use data up to t.
  * No web, file or database code in here.
"""
