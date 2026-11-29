"""API: a small local FastAPI app that serves engine results to the dashboard."""

from marketstrategyboard.api.app import create_app
from marketstrategyboard.api.state import BoardState

__all__ = ["BoardState", "create_app"]
