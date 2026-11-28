from typing import Literal

from pydantic import SecretStr, field_validator

from app.monitoring.schemas import Contract

Role = Literal["reader", "operator", "admin"]


def valid_token(value: str) -> bool:
    return (
        32 <= len(value) <= 256
        and value.isascii()
        and all(character.isalnum() or character in "-_" for character in value)
    )


class Credential(Contract):
    role: Role
    token: SecretStr

    @field_validator("token")
    @classmethod
    def secure_token(cls, token: SecretStr) -> SecretStr:
        if not valid_token(token.get_secret_value()):
            raise ValueError("Use a random token of 32–256 URL-safe characters")
        return token
