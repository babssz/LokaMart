"""Fixture integration test: database PostgreSQL khusus testing + klien API."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import models  # noqa: F401  (supaya semua tabel terdaftar di Base)
from database import Base, SessionLocal, engine
from main import app
from models import User
from security import hash_password
from tests.integration.helpers import PASSWORD, headers, login, make_user

TABEL = (
    "order_items, payments, orders, cart_items, carts, products, "
    "stores, categories, users"
)


@pytest.fixture(scope="session", autouse=True)
def siapkan_database():
    """Buat tabel di database testing. Berhenti kalau bukan database *_test."""
    nama = engine.url.database or ""
    if not nama.endswith("_test"):
        pytest.exit(
            f"Integration test dihentikan: database '{nama}' bukan database testing "
            "(namanya harus berakhiran _test). Data kamu aman.",
            returncode=2,
        )
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture(scope="session", autouse=True)
def bcrypt_cepat():
    """Hash password dibuat ringan KHUSUS di tes (di aplikasi asli tetap berat).

    Tanpa ini tiap tes membuat beberapa akun dan suite jadi berpuluh kali lebih lambat.
    Hash tetap format bcrypt yang valid, jadi verifikasi password diuji apa adanya.
    """
    import bcrypt

    asli = bcrypt.gensalt
    mp = pytest.MonkeyPatch()
    mp.setattr(bcrypt, "gensalt", lambda rounds=4, prefix=b"2b": asli(rounds=4, prefix=prefix))
    yield
    mp.undo()


@pytest.fixture(autouse=True)
def bersihkan_data():
    """Kosongkan semua tabel setelah tiap tes, supaya tes saling terpisah."""
    yield
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABEL} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def sql():
    """Jalankan query mentah dan ambil nilai pertama (untuk memeriksa isi database)."""

    def run(query: str, **params):
        with engine.connect() as conn:
            return conn.execute(text(query), params).scalar()

    return run


def _buat_admin(client, email: str):
    with SessionLocal() as db:
        db.add(
            User(
                name="Admin",
                email=email,
                password=hash_password(PASSWORD),
                role="admin",
                is_active=True,
            )
        )
        db.commit()
    return headers(login(client, email))


@pytest.fixture
def admin_headers(client):
    return _buat_admin(client, "admin@lokamart.com")


@pytest.fixture
def seller(client):
    return make_user(client, "siti@gmail.com", "penjual", store_name="Toko Siti")


@pytest.fixture
def seller2(client):
    return make_user(client, "andi@gmail.com", "penjual", store_name="Toko Andi")


@pytest.fixture
def buyer(client):
    return make_user(client, "budi@gmail.com", "pembeli")


@pytest.fixture
def buyer2(client):
    return make_user(client, "budi2@gmail.com", "pembeli")


@pytest.fixture
def category(client, admin_headers):
    r = client.post(
        "/categories", json={"category_name": "Batik & Tenun"}, headers=admin_headers
    )
    assert r.status_code == 201, r.text
    return r.json()["category_id"]
