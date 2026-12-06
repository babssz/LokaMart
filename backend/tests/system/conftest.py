"""System test memakai fixture yang sama dengan integration test
(database PostgreSQL khusus testing, klien API, akun contoh)."""
from tests.integration.conftest import (  # noqa: F401
    admin_headers,
    bcrypt_cepat,
    bersihkan_data,
    buyer,
    buyer2,
    category,
    client,
    seller,
    seller2,
    siapkan_database,
    sql,
)
