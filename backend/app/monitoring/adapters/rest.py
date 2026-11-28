from threading import Event
from time import monotonic

import httpx
from sqlalchemy.exc import SQLAlchemyError

from app.monitoring.adapters.base import TransportFailure
from app.monitoring.connections import RESTEndpoint
from app.monitoring.source_runtime import SourceSink, SourceStopped


class RESTSourceAdapter:
    def __init__(self, endpoint: RESTEndpoint, sink: SourceSink, max_bytes: int) -> None:
        self.endpoint = endpoint
        self.sink = sink
        self.max_bytes = max_bytes

    def fetch(self, client: httpx.Client, stop: Event) -> bytes | None:
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        if self.endpoint.token is not None:
            headers["Authorization"] = f"Bearer {self.endpoint.token.get_secret_value()}"
        deadline = monotonic() + self.endpoint.timeout_seconds
        with client.stream("GET", str(self.endpoint.url), headers=headers) as response:
            if not response.is_success:
                raise TransportFailure(f"http_{response.status_code}")
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise TransportFailure("unsupported_encoding")
            body = bytearray()
            for chunk in response.iter_raw():
                if stop.is_set():
                    return None
                if monotonic() > deadline:
                    raise TransportFailure("timeout")
                if len(body) + len(chunk) > self.max_bytes:
                    raise TransportFailure("body_too_large")
                body.extend(chunk)
            return bytes(body) if not stop.is_set() else None

    def run(self, stop: Event) -> None:
        failures = 0
        with httpx.Client(
            timeout=self.endpoint.timeout_seconds,
            follow_redirects=False,
            trust_env=False,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
        ) as client:
            while not stop.is_set():
                try:
                    body = self.fetch(client, stop)
                    if body is None:
                        return
                    self.sink.receive(body, batch=True)
                    failures = 0
                except SourceStopped:
                    return
                except (TransportFailure, httpx.RequestError, SQLAlchemyError) as exc:
                    failures += 1
                    code = (
                        str(exc)
                        if isinstance(exc, TransportFailure)
                        else "database"
                        if isinstance(exc, SQLAlchemyError)
                        else "timeout"
                        if isinstance(exc, httpx.TimeoutException)
                        else "connection"
                    )
                    try:
                        self.sink.failure(code)
                    except SourceStopped:
                        return
                    except SQLAlchemyError:
                        pass
                factor = 2 ** min(failures, 6)
                stop.wait(min(3600, self.endpoint.poll_seconds * factor))
