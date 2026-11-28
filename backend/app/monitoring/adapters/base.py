from threading import Event
from typing import Protocol


class NetworkAdapter(Protocol):
    def run(self, stop: Event) -> None: ...


class TransportFailure(Exception):
    """An operator-facing diagnostic code with no connection details."""
