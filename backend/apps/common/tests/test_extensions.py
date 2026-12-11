from __future__ import annotations

import pytest
from django.db import connection


@pytest.mark.django_db
def test_postgres_extensions_installed() -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT extname FROM pg_extension "
            "WHERE extname IN ('vector', 'pg_trgm') ORDER BY extname"
        )
        installed = {row[0] for row in cursor.fetchall()}

    assert installed == {"pg_trgm", "vector"}
