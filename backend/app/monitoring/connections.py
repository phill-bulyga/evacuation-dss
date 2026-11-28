from typing import Annotated, Literal, Self

from pydantic import Field, HttpUrl, SecretStr, StringConstraints, model_validator

from app.monitoring.schemas import Contract, Identifier

DataClass = Literal["test", "live"]


class Endpoint(Contract):
    source_id: Identifier
    data_class: DataClass = "test"
    timeout_seconds: Annotated[float, Field(gt=0, le=30)] = 5


class RESTEndpoint(Endpoint):
    type: Literal["rest"]
    url: HttpUrl
    token: SecretStr | None = None
    poll_seconds: Annotated[float, Field(ge=0.25, le=3600)] = 5

    @model_validator(mode="after")
    def safe_url(self) -> Self:
        if self.url.username is not None or self.url.password is not None or self.url.fragment:
            raise ValueError("Connector URL must not contain user credentials or a fragment")
        if self.token is not None and self.url.scheme != "https":
            raise ValueError("REST credentials require HTTPS")
        return self


class MQTTEndpoint(Endpoint):
    type: Literal["mqtt"]
    host: Annotated[
        str, StringConstraints(min_length=1, max_length=253, pattern=r"^[a-zA-Z0-9_.:\-]+$")
    ]
    port: Annotated[int, Field(ge=1, le=65535)] = 8883
    tls: bool = True
    topic: Annotated[str, StringConstraints(min_length=1, max_length=256)]
    username: SecretStr | None = None
    password: SecretStr | None = None

    @model_validator(mode="after")
    def safe_subscription(self) -> Self:
        if any(ord(character) < 32 or character in "+#" for character in self.topic):
            raise ValueError("MQTT subscriptions must specify one exact topic")
        if self.topic.startswith("$"):
            raise ValueError("Reserved MQTT topics are excluded")
        if self.password is not None and self.username is None:
            raise ValueError("MQTT password requires a username")
        if (self.username is not None or self.password is not None) and not self.tls:
            raise ValueError("MQTT credentials require TLS")
        return self


NetworkEndpoint = Annotated[RESTEndpoint | MQTTEndpoint, Field(discriminator="type")]
