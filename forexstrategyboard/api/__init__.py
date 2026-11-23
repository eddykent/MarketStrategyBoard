"""API: a small local FastAPI app that serves engine results to the dashboard."""

from forexstrategyboard.api.app import create_app
from forexstrategyboard.api.state import BoardState

__all__ = ["BoardState", "create_app"]
