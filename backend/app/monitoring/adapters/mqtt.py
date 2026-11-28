import hashlib
import ssl
from threading import Event
from time import monotonic

from paho.mqtt import client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from paho.mqtt.properties import Properties
from paho.mqtt.reasoncodes import ReasonCode
from sqlalchemy.exc import SQLAlchemyError

from app.monitoring.adapters.base import TransportFailure
from app.monitoring.connections import MQTTEndpoint
from app.monitoring.source_runtime import SourceSink, SourceStopped


class MQTTSourceAdapter:
    def __init__(self, endpoint: MQTTEndpoint, sink: SourceSink, connector_id: str) -> None:
        self.endpoint = endpoint
        self.sink = sink
        # Stable per connection and source so QoS 1 messages survive a process restart.
        identity = f"{connector_id}:{endpoint.source_id}:{endpoint.topic}"
        digest = hashlib.sha256(identity.encode()).hexdigest()
        self.client_id = f"evac-{digest[:18]}"

    def session(self, stop: Event) -> None:
        acknowledged = False
        client = mqtt.Client(
            CallbackAPIVersion.VERSION2,
            client_id=self.client_id,
            clean_session=False,
            protocol=mqtt.MQTTv311,
            reconnect_on_failure=False,
            manual_ack=True,
        )
        client.connect_timeout = self.endpoint.timeout_seconds
        if self.endpoint.tls:
            client.tls_set_context(ssl.create_default_context())
        if self.endpoint.username is not None:
            secret = self.endpoint.password.get_secret_value() if self.endpoint.password else None
            client.username_pw_set(self.endpoint.username.get_secret_value(), secret)

        def connected(
            connection: mqtt.Client,
            _data: object,
            _flags: mqtt.ConnectFlags,
            reason: ReasonCode,
            _properties: Properties | None,
        ) -> None:
            if reason.is_failure:
                raise TransportFailure("mqtt_connect_refused")
            code, _ = connection.subscribe(self.endpoint.topic, qos=1)
            if code != mqtt.MQTT_ERR_SUCCESS:
                raise TransportFailure("mqtt_subscribe_failed")

        def subscribed(
            _connection: mqtt.Client,
            _data: object,
            _mid: int,
            reasons: list[ReasonCode],
            _properties: Properties | None,
        ) -> None:
            nonlocal acknowledged
            if not reasons or any(reason.is_failure or reason != 1 for reason in reasons):
                raise TransportFailure("mqtt_subscribe_refused")
            self.sink.contact()
            acknowledged = True

        def received(connection: mqtt.Client, _data: object, message: mqtt.MQTTMessage) -> None:
            if stop.is_set():
                raise SourceStopped
            if message.topic != self.endpoint.topic:
                raise TransportFailure("mqtt_unexpected_topic")
            self.sink.receive(message.payload)
            if message.qos and connection.ack(message.mid, message.qos) != mqtt.MQTT_ERR_SUCCESS:
                raise TransportFailure("mqtt_ack_failed")

        client.on_connect = connected
        client.on_subscribe = subscribed
        client.on_message = received
        try:
            result = client.connect(self.endpoint.host, self.endpoint.port, keepalive=15)
            if result != mqtt.MQTT_ERR_SUCCESS:
                raise TransportFailure("mqtt_connect_failed")
            deadline = monotonic() + self.endpoint.timeout_seconds
            heartbeat = monotonic() + 10
            while not stop.is_set():
                if client.loop(timeout=0.5) != mqtt.MQTT_ERR_SUCCESS:
                    raise TransportFailure("mqtt_disconnected")
                now = monotonic()
                if not acknowledged and now > deadline:
                    raise TransportFailure("mqtt_subscribe_timeout")
                if acknowledged and now > heartbeat:
                    self.sink.contact(reset=False)
                    heartbeat = now + 10
        finally:
            client.disconnect()

    def run(self, stop: Event) -> None:
        failures = 0
        while not stop.is_set():
            connected_at = monotonic()
            try:
                self.session(stop)
                return
            except SourceStopped:
                return
            except (TransportFailure, OSError, SQLAlchemyError) as exc:
                failures = 1 if monotonic() - connected_at >= 30 else failures + 1
                code = (
                    str(exc)
                    if isinstance(exc, TransportFailure)
                    else "database"
                    if isinstance(exc, SQLAlchemyError)
                    else "mqtt_connection"
                )
                try:
                    self.sink.failure(code)
                except SourceStopped:
                    return
                except SQLAlchemyError:
                    pass
                stop.wait(min(60, 2 ** min(failures, 6)))
