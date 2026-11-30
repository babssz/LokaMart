"""Integration test: kelola pengguna, profil, dan laporan."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from database import SessionLocal
from models import User
from security import hash_password
from tests.integration.helpers import (
    PASSWORD,
    add_to_cart,
    checkout,
    headers,
    login,
    make_order,
    make_product,
    make_user,
)


class TestKelolaPengguna:
    def test_admin_melihat_daftar_pengguna(self, client, admin_headers, seller, buyer):
        r = client.get("/users", headers=admin_headers)
        assert r.status_code == 200
        assert r.json()["total"] == 3  # admin, penjual, pembeli
        assert all("password" not in u for u in r.json()["items"])

    def test_filter_peran_dan_pencarian(self, client, admin_headers, seller, buyer):
        r = client.get("/users", params={"role": "penjual"}, headers=admin_headers).json()
        assert [u["email"] for u in r["items"]] == ["siti@gmail.com"]
        r = client.get("/users", params={"q": "BUDI"}, headers=admin_headers).json()
        assert [u["email"] for u in r["items"]] == ["budi@gmail.com"]

    def test_hanya_admin_boleh_mengelola_pengguna(self, client, seller, buyer):
        assert client.get("/users", headers=seller.headers).status_code == 403
        assert client.get("/users", headers=buyer.headers).status_code == 403
        r = client.patch(f"/users/{buyer.id}/status", json={"is_active": False}, headers=seller.headers)
        assert r.status_code == 403

    def test_nonaktifkan_dan_aktifkan_kembali(self, client, admin_headers, buyer):
        client.patch(f"/users/{buyer.id}/status", json={"is_active": False}, headers=admin_headers)
        assert client.post("/auth/login", json={"email": buyer.email, "password": PASSWORD}).status_code == 403
        assert client.get("/auth/me", headers=buyer.headers).status_code == 401
        client.patch(f"/users/{buyer.id}/status", json={"is_active": True}, headers=admin_headers)
        assert client.post("/auth/login", json={"email": buyer.email, "password": PASSWORD}).status_code == 200

    def test_admin_tidak_bisa_menonaktifkan_diri_sendiri(self, client, admin_headers):
        me = client.get("/auth/me", headers=admin_headers).json()
        r = client.patch(f"/users/{me['user_id']}/status", json={"is_active": False}, headers=admin_headers)
        assert r.status_code == 400

    def test_admin_tidak_bisa_menonaktifkan_admin_lain(self, client, admin_headers):
        with SessionLocal() as db:
            db.add(User(name="Admin 2", email="admin2@lokamart.com", password=hash_password(PASSWORD), role="admin"))
            db.commit()
        admin2 = client.post("/auth/login", json={"email": "admin2@lokamart.com", "password": PASSWORD}).json()["user"]
        r = client.patch(f"/users/{admin2['user_id']}/status", json={"is_active": False}, headers=admin_headers)
        assert r.status_code == 403

    def test_pengguna_tidak_ada(self, client, admin_headers):
        r = client.patch("/users/999/status", json={"is_active": False}, headers=admin_headers)
        assert r.status_code == 404


class TestProfil:
    def test_ubah_data_diri(self, client, buyer):
        r = client.put(
            "/profile",
            json={"name": "Budi Santoso", "phone": "08123456789", "address": "Jl. Perintis, Makassar"},
            headers=buyer.headers,
        )
        assert r.status_code == 200
        me = client.get("/auth/me", headers=buyer.headers).json()
        assert me["name"] == "Budi Santoso"
        assert me["phone"] == "08123456789"
        assert me["email"] == "budi@gmail.com"  # email tidak berubah

    def test_nama_kosong_ditolak(self, client, buyer):
        assert client.put("/profile", json={"name": ""}, headers=buyer.headers).status_code == 422

    def test_ganti_password(self, client, buyer):
        r = client.put("/profile/password", json={"old_password": "salah12345", "new_password": "baru12345"}, headers=buyer.headers)
        assert r.status_code == 400
        r = client.put("/profile/password", json={"old_password": PASSWORD, "new_password": "baru12345"}, headers=buyer.headers)
        assert r.status_code == 204
        assert client.post("/auth/login", json={"email": buyer.email, "password": PASSWORD}).status_code == 401
        assert client.post("/auth/login", json={"email": buyer.email, "password": "baru12345"}).status_code == 200

    def test_password_baru_terlalu_pendek_ditolak(self, client, buyer):
        r = client.put("/profile/password", json={"old_password": PASSWORD, "new_password": "123"}, headers=buyer.headers)
        assert r.status_code == 422

    def test_profil_toko_penjual(self, client, seller, category):
        pid = make_product(client, seller, category)["product_id"]
        r = client.put(
            "/profile/store",
            json={"store_name": "Sanggar Siti", "description": "Batik tulis", "address": "Makassar"},
            headers=seller.headers,
        )
        assert r.status_code == 200
        assert client.get("/profile/store", headers=seller.headers).json()["store_name"] == "Sanggar Siti"
        # perubahan nama toko ikut tampil di produk
        assert client.get(f"/products/{pid}").json()["store_name"] == "Sanggar Siti"

    def test_profil_toko_hanya_untuk_penjual(self, client, buyer):
        assert client.get("/profile/store", headers=buyer.headers).status_code == 403
        assert client.put("/profile/store", json={"store_name": "X"}, headers=buyer.headers).status_code == 403


class TestLaporan:
    def _siapkan_penjualan(self, client, seller, buyer, category):
        """Satu pesanan aktif (200.000, qty 2) dan satu yang dibatalkan (100.000, qty 1)."""
        produk = make_product(client, seller, category, price=100000, stock=20)
        add_to_cart(client, buyer, produk["product_id"], 2)
        checkout(client, buyer, "e_wallet")
        add_to_cart(client, buyer, produk["product_id"], 1)
        batal = checkout(client, buyer, "transfer_bank").json()[0]
        client.patch(f"/orders/{batal['order_id']}/status", json={"status": "dibatalkan"}, headers=seller.headers)
        return produk

    def test_laporan_penjualan_tidak_menghitung_pesanan_batal(self, client, seller, buyer, category):
        produk = self._siapkan_penjualan(client, seller, buyer, category)
        r = client.get("/reports/sales", headers=seller.headers)
        assert r.status_code == 200
        lap = r.json()
        assert lap["total_orders"] == 1
        assert Decimal(lap["total_revenue"]) == Decimal("200000")
        assert lap["total_items_sold"] == 2
        assert lap["orders_by_status"] == {"dibayar": 1, "dibatalkan": 1}
        assert lap["top_products"][0]["product_id"] == produk["product_id"]
        assert lap["top_products"][0]["quantity_sold"] == 2
        assert len(lap["daily"]) == 1 and lap["daily"][0]["orders"] == 1

    def test_laporan_kosong_bukan_error(self, client, seller):
        lap = client.get("/reports/sales", headers=seller.headers).json()
        assert lap["total_orders"] == 0
        assert Decimal(lap["total_revenue"]) == 0
        assert lap["daily"] == [] and lap["top_products"] == []

    def test_rentang_tanggal(self, client, seller, buyer, category):
        self._siapkan_penjualan(client, seller, buyer, category)
        hari_ini = date.today()
        dalam = client.get("/reports/sales", params={"start_date": str(hari_ini - timedelta(days=1)), "end_date": str(hari_ini + timedelta(days=1))}, headers=seller.headers).json()
        luar = client.get("/reports/sales", params={"start_date": str(hari_ini + timedelta(days=2)), "end_date": str(hari_ini + timedelta(days=5))}, headers=seller.headers).json()
        assert dalam["total_orders"] == 1
        assert luar["total_orders"] == 0

    def test_tanggal_terbalik_ditolak(self, client, seller):
        r = client.get("/reports/sales", params={"start_date": "2026-11-30", "end_date": "2026-11-01"}, headers=seller.headers)
        assert r.status_code == 400

    def test_format_tanggal_salah_ditolak(self, client, seller):
        assert client.get("/reports/sales", params={"start_date": "kemarin"}, headers=seller.headers).status_code == 422

    def test_penjual_hanya_melihat_tokonya_sendiri(self, client, seller, seller2, buyer, category):
        self._siapkan_penjualan(client, seller, buyer, category)
        lap = client.get("/reports/sales", headers=seller2.headers).json()
        assert lap["total_orders"] == 0

    def test_laporan_transaksi_admin_gabungan_semua_toko(self, client, seller, seller2, buyer, category, admin_headers):
        self._siapkan_penjualan(client, seller, buyer, category)
        make_order(client, buyer, seller2, category, price=50000, qty=1, name="Bakul")
        lap = client.get("/reports/transactions", headers=admin_headers).json()
        assert lap["total_orders"] == 2
        assert Decimal(lap["total_revenue"]) == Decimal("250000")
        # diurutkan dari pendapatan terbesar
        assert [s["store_name"] for s in lap["by_store"]] == ["Toko Siti", "Toko Andi"]
        metode = {m["payment_method"]: m for m in lap["by_payment_method"]}
        assert metode["e_wallet"]["count"] == 2  # pesanan batal (transfer_bank) tidak dihitung
        assert "transfer_bank" not in metode

    def test_laporan_dibatasi_per_role(self, client, seller, buyer, admin_headers):
        assert client.get("/reports/sales", headers=buyer.headers).status_code == 403
        assert client.get("/reports/sales", headers=admin_headers).status_code == 403
        assert client.get("/reports/transactions", headers=seller.headers).status_code == 403
        assert client.get("/reports/transactions", headers=buyer.headers).status_code == 403
        assert client.get("/reports/sales").status_code in (401, 403)
