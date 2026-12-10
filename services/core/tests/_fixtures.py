"""테스트 모듈이 import 하는 공용 타입 (conftest 는 직접 import 하지 않는다)."""

from dataclasses import dataclass

import httpx
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class DbClient:
    client: httpx.AsyncClient
    session: AsyncSession  # 테스트 데이터 넣기용
