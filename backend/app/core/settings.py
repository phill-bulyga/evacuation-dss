from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.monitoring.access import Credential
from app.monitoring.connections import NetworkEndpoint
from app.monitoring.delivery import DeliveryPolicy
from app.monitoring.fusion import FusionPolicy
from app.monitoring.schemas import Identifier
from app.monitoring.water_level import WaterStation


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    database_url: str
    monitoring_auth_required: bool = False
    monitoring_auth_users: dict[Identifier, Credential] = Field(
        default_factory=dict, max_length=256
    )
    monitoring_session_seconds: int = Field(default=28_800, ge=60, le=86_400)
    monitoring_secure_cookie: bool = False
    monitoring_connectors: dict[str, NetworkEndpoint] = Field(default_factory=dict)
    monitoring_max_collectors: int = Field(default=16, ge=1, le=128)
    monitoring_redis_url: str | None = None
    monitoring_stream: str = "evacuation:monitoring:v1"
    monitoring_delivery: DeliveryPolicy = Field(default_factory=DeliveryPolicy)
    monitoring_fusion: FusionPolicy = Field(default_factory=FusionPolicy)
    monitoring_water_stations: dict[Identifier, WaterStation] = Field(
        default_factory=dict, max_length=128
    )
    monitoring_max_event_bytes: int = Field(default=262144, gt=0)
    monitoring_max_import_bytes: int = Field(default=2_097_152, gt=0)
    monitoring_max_import_items: int = Field(default=1000, gt=0)
    monitoring_max_future_seconds: int = Field(default=60, ge=0)

    @model_validator(mode="after")
    def unique_credentials(self) -> Self:
        tokens = {user.token.get_secret_value() for user in self.monitoring_auth_users.values()}
        if len(tokens) != len(self.monitoring_auth_users):
            raise ValueError("Monitoring account tokens must be distinct")
        return self

    @model_validator(mode="after")
    def unique_water_sources(self) -> Self:
        sources = [source for station in self.monitoring_water_stations.values()
                   for source in station.sources]
        if len(sources) != len(set(sources)):
            raise ValueError("A source can belong to only one water station")
        return self


settings = Settings()
