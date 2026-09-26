from collections.abc import Generator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.decision import GroupDecisionService

decision_service = GroupDecisionService()


def get_session() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session


def get_service() -> GroupDecisionService:
    return decision_service


SessionDependency = Annotated[Session, Depends(get_session)]
ServiceDependency = Annotated[GroupDecisionService, Depends(get_service)]
