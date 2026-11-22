"""API: a small local FastAPI app that serves engine results to the dashboard."""

from fxboard.api.app import create_app
from fxboard.api.state import BoardState

__all__ = ["BoardState", "create_app"]
