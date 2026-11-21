"""Data layer: adapters that fetch candles from a provider, and the Parquet cache.

Step 2 of the plan (see DESIGN.md): a shared adapter interface, a CSV adapter
for offline testing, then OANDA, then Parquet storage that downloads only what's missing.
"""
