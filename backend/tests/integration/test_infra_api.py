"""Integration test: koneksi database, CORS, dan batasan integritas di database."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from database import SessionLocal, engine
from models import User
from tests.integration.helpers import add_to_cart, make_product


class TestKoneksi:
    def test_health(self, client):
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json() == {"status": "ok"}

    def test_api_terhubung_ke_database(self, client):
        r = client.get("/health/db")
        assert r.status_code == 200
        assert r.json() == {"database": "connected"}

    def test_cors_mengizinkan_frontend(self, client):
        r = client.options(
            "/products",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"

    def test_cors_menolak_origin_lain(self, client):
        r = client.options(
            "/products",
            headers={
                "Origin": "http://situs-jahat.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert r.headers.get("access-control-allow-origin") is None


class TestBatasanDatabase:
    """Aturan yang dijaga database sendiri, walau kode aplikasi lolos."""

    def _user(self, **kw):
        data = dict(name="X", email="x@x.com", password="hash", role="pembeli")
        data.update(kw)
        return User(**data)

    def test_email_harus_unik(self):
        with SessionLocal() as db:
            db.add(self._user())
            db.commit()
        with pytest.raises(IntegrityError):
            with SessionLocal() as db:
                db.add(self._user(name="Lain"))
                db.commit()

    def test_role_di_luar_daftar_ditolak(self):
        with pytest.raises(IntegrityError):
            with SessionLocal() as db:
                db.add(self._user(role="hacker"))
                db.commit()

    def test_stok_negatif_ditolak(self, client, seller, category):
        produk = make_product(client, seller, category)
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    text("UPDATE products SET stock = -1 WHERE product_id = :p"),
                    {"p": produk["product_id"]},
                )

    def test_produk_tidak_bisa_dobel_di_keranjang(self, client, seller, buyer, category):
        produk = make_product(client, seller, category)
        add_to_cart(client, buyer, produk["product_id"])
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO cart_items (cart_id, product_id, quantity) "
                        "SELECT cart_id, :p, 1 FROM carts LIMIT 1"
                    ),
                    {"p": produk["product_id"]},
                )

    def test_jumlah_keranjang_harus_positif(self, client, seller, buyer, category):
        produk = make_product(client, seller, category)
        add_to_cart(client, buyer, produk["product_id"])
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(text("UPDATE cart_items SET quantity = 0"))

    def test_foreign_key_menolak_data_yatim(self):
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO order_items (order_id, product_id, quantity, price, subtotal) "
                        "VALUES (999, 999, 1, 1000, 1000)"
                    )
                )

    def test_satu_pengguna_satu_toko(self, client, seller):
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO stores (user_id, store_name) VALUES (:u, 'Toko Kedua')"
                    ),
                    {"u": seller.id},
                )
