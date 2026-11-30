"""Integration test: checkout, pesanan, alur status, dan hak akses pesanan."""
from decimal import Decimal

import pytest

from tests.integration.helpers import (
    add_to_cart,
    checkout,
    make_order,
    make_product,
)


def stok(client, pid):
    return client.get(f"/products/{pid}").json()["stock"]


class TestCheckout:
    def test_dipecah_per_toko_stok_berkurang_keranjang_kosong(
        self, client, seller, seller2, buyer, category
    ):
        p1 = make_product(client, seller, category, price=100000, stock=10)
        p2 = make_product(client, seller2, category, name="Bakul", price=50000, stock=5)
        add_to_cart(client, buyer, p1["product_id"], 2)
        add_to_cart(client, buyer, p2["product_id"], 1)

        r = checkout(client, buyer, "e_wallet")
        assert r.status_code == 201
        pesanan = {o["store_name"]: o for o in r.json()}
        assert set(pesanan) == {"Toko Siti", "Toko Andi"}
        assert Decimal(pesanan["Toko Siti"]["total_amount"]) == Decimal("200000")
        assert Decimal(pesanan["Toko Andi"]["total_amount"]) == Decimal("50000")
        for o in pesanan.values():
            assert o["status"] == "dibayar"
            assert o["payment"]["payment_status"] == "berhasil"
            assert o["payment"]["payment_method"] == "e_wallet"
            assert o["buyer_name"] == "Budi"

        assert stok(client, p1["product_id"]) == 8
        assert stok(client, p2["product_id"]) == 4
        assert client.get("/cart", headers=buyer.headers).json()["items"] == []

    def test_keranjang_kosong_ditolak(self, client, buyer):
        r = checkout(client, buyer)
        assert r.status_code == 400

    def test_admin_tidak_bisa_checkout(self, client, admin_headers):
        r = client.post("/orders/checkout", json={"payment_method": "e_wallet"}, headers=admin_headers)
        assert r.status_code == 403

    def test_penjual_bisa_membeli_dari_toko_lain(self, client, seller, seller2, category):
        pid = make_product(client, seller2, category, stock=5)["product_id"]
        add_to_cart(client, seller, pid, 1)
        r = checkout(client, seller)
        assert r.status_code == 201
        assert r.json()[0]["store_name"] == "Toko Andi"
        assert r.json()[0]["buyer_name"] == "Siti"

    def test_metode_pembayaran_tidak_dikenal_ditolak(self, client, seller, buyer, category):
        pid = make_product(client, seller, category)["product_id"]
        add_to_cart(client, buyer, pid)
        r = client.post("/orders/checkout", json={"payment_method": "bitcoin"}, headers=buyer.headers)
        assert r.status_code == 422

    def test_stok_kurang_semua_atau_tidak_sama_sekali(self, client, seller, seller2, buyer, category, sql):
        p1 = make_product(client, seller, category, stock=5)
        p2 = make_product(client, seller2, category, name="Bakul", stock=5)
        add_to_cart(client, buyer, p1["product_id"], 3)
        add_to_cart(client, buyer, p2["product_id"], 1)
        # stok produk pertama turun di bawah jumlah di keranjang
        client.patch(f"/products/{p1['product_id']}/stock", json={"stock": 2}, headers=seller.headers)

        r = checkout(client, buyer)
        assert r.status_code == 409
        assert "Stok" in r.json()["detail"]
        # tidak ada yang berubah
        assert sql("SELECT COUNT(*) FROM orders") == 0
        assert sql("SELECT COUNT(*) FROM payments") == 0
        assert stok(client, p1["product_id"]) == 2
        assert stok(client, p2["product_id"]) == 5
        assert len(client.get("/cart", headers=buyer.headers).json()["items"]) == 2

    def test_produk_disembunyikan_setelah_masuk_keranjang_ditolak(self, client, seller, buyer, category, admin_headers):
        pid = make_product(client, seller, category)["product_id"]
        add_to_cart(client, buyer, pid)
        client.patch(f"/products/{pid}/status", json={"status": "disembunyikan"}, headers=admin_headers)
        assert checkout(client, buyer).status_code == 409

    def test_harga_pesanan_dibekukan_saat_checkout(self, client, seller, buyer, category):
        produk, pesanan = make_order(client, buyer, seller, category, price=100000, qty=2)
        client.put(
            f"/products/{produk['product_id']}",
            json={"category_id": category, "product_name": "Kain Batik", "price": 999999},
            headers=seller.headers,
        )
        detail = client.get(f"/orders/{pesanan['order_id']}", headers=buyer.headers).json()
        assert Decimal(detail["items"][0]["price"]) == Decimal("100000")
        assert Decimal(detail["total_amount"]) == Decimal("200000")

    def test_checkout_dua_kali_tidak_menggandakan_pesanan(self, client, seller, buyer, category):
        pid = make_product(client, seller, category, stock=10)["product_id"]
        add_to_cart(client, buyer, pid, 2)
        assert checkout(client, buyer).status_code == 201
        assert checkout(client, buyer).status_code == 400
        assert client.get("/orders", headers=buyer.headers).json()["total"] == 1
        assert stok(client, pid) == 8


class TestAlurStatus:
    def test_alur_lengkap_penjual_lalu_pembeli(self, client, seller, buyer, category):
        _, pesanan = make_order(client, buyer, seller, category)
        oid = pesanan["order_id"]

        r = client.patch(f"/orders/{oid}/status", json={"status": "diproses"}, headers=seller.headers)
        assert r.status_code == 200 and r.json()["status"] == "diproses"
        r = client.patch(f"/orders/{oid}/status", json={"status": "dikirim"}, headers=seller.headers)
        assert r.status_code == 200 and r.json()["status"] == "dikirim"
        r = client.patch(f"/orders/{oid}/complete", headers=buyer.headers)
        assert r.status_code == 200 and r.json()["status"] == "selesai"

    def test_tidak_bisa_loncat_status(self, client, seller, buyer, category):
        _, pesanan = make_order(client, buyer, seller, category)
        r = client.patch(f"/orders/{pesanan['order_id']}/status", json={"status": "dikirim"}, headers=seller.headers)
        assert r.status_code == 409

    def test_penjual_tidak_bisa_menandai_selesai(self, client, seller, buyer, category):
        _, pesanan = make_order(client, buyer, seller, category)
        r = client.patch(f"/orders/{pesanan['order_id']}/status", json={"status": "selesai"}, headers=seller.headers)
        assert r.status_code == 422

    def test_setelah_dikirim_penjual_tidak_bisa_membatalkan(self, client, seller, buyer, category):
        _, pesanan = make_order(client, buyer, seller, category)
        oid = pesanan["order_id"]
        client.patch(f"/orders/{oid}/status", json={"status": "diproses"}, headers=seller.headers)
        client.patch(f"/orders/{oid}/status", json={"status": "dikirim"}, headers=seller.headers)
        r = client.patch(f"/orders/{oid}/status", json={"status": "dibatalkan"}, headers=seller.headers)
        assert r.status_code == 409

    def test_pembatalan_mengembalikan_stok_dan_pembayaran(self, client, seller, buyer, category):
        produk, pesanan = make_order(client, buyer, seller, category, stock=10, qty=2)
        assert stok(client, produk["product_id"]) == 8
        r = client.patch(f"/orders/{pesanan['order_id']}/status", json={"status": "dibatalkan"}, headers=seller.headers)
        assert r.status_code == 200
        assert r.json()["status"] == "dibatalkan"
        assert r.json()["payment"]["payment_status"] == "dikembalikan"
        assert stok(client, produk["product_id"]) == 10

    def test_pesanan_yang_sudah_dibatalkan_tidak_bisa_diubah_lagi(self, client, seller, buyer, category):
        _, pesanan = make_order(client, buyer, seller, category)
        oid = pesanan["order_id"]
        client.patch(f"/orders/{oid}/status", json={"status": "dibatalkan"}, headers=seller.headers)
        r = client.patch(f"/orders/{oid}/status", json={"status": "diproses"}, headers=seller.headers)
        assert r.status_code == 409

    def test_pembatalan_dua_kali_tidak_menggandakan_stok(self, client, seller, buyer, category):
        produk, pesanan = make_order(client, buyer, seller, category, stock=10, qty=2)
        oid = pesanan["order_id"]
        client.patch(f"/orders/{oid}/status", json={"status": "dibatalkan"}, headers=seller.headers)
        client.patch(f"/orders/{oid}/status", json={"status": "dibatalkan"}, headers=seller.headers)
        assert stok(client, produk["product_id"]) == 10

    def test_penjual_lain_dan_pembeli_tidak_bisa_mengubah_status(self, client, seller, seller2, buyer, category):
        _, pesanan = make_order(client, buyer, seller, category)
        url = f"/orders/{pesanan['order_id']}/status"
        assert client.patch(url, json={"status": "diproses"}, headers=seller2.headers).status_code == 404
        assert client.patch(url, json={"status": "diproses"}, headers=buyer.headers).status_code == 403

    def test_status_pesanan_tidak_ada(self, client, seller):
        r = client.patch("/orders/999/status", json={"status": "diproses"}, headers=seller.headers)
        assert r.status_code == 404


class TestPesananDiterima:
    def _kirim(self, client, seller, oid):
        client.patch(f"/orders/{oid}/status", json={"status": "diproses"}, headers=seller.headers)
        client.patch(f"/orders/{oid}/status", json={"status": "dikirim"}, headers=seller.headers)

    def test_hanya_bisa_saat_sudah_dikirim(self, client, seller, buyer, category):
        _, pesanan = make_order(client, buyer, seller, category)
        oid = pesanan["order_id"]
        assert client.patch(f"/orders/{oid}/complete", headers=buyer.headers).status_code == 409
        client.patch(f"/orders/{oid}/status", json={"status": "diproses"}, headers=seller.headers)
        assert client.patch(f"/orders/{oid}/complete", headers=buyer.headers).status_code == 409

    def test_tidak_bisa_dua_kali(self, client, seller, buyer, category):
        _, pesanan = make_order(client, buyer, seller, category)
        oid = pesanan["order_id"]
        self._kirim(client, seller, oid)
        assert client.patch(f"/orders/{oid}/complete", headers=buyer.headers).status_code == 200
        assert client.patch(f"/orders/{oid}/complete", headers=buyer.headers).status_code == 409

    def test_pembeli_lain_dan_penjual_ditolak(self, client, seller, buyer, buyer2, category):
        _, pesanan = make_order(client, buyer, seller, category)
        oid = pesanan["order_id"]
        self._kirim(client, seller, oid)
        assert client.patch(f"/orders/{oid}/complete", headers=buyer2.headers).status_code == 404
        assert client.patch(f"/orders/{oid}/complete", headers=seller.headers).status_code == 404
        assert client.get(f"/orders/{oid}", headers=buyer.headers).json()["status"] == "dikirim"

    def test_penjual_yang_membeli_bisa_konfirmasi_pesanannya(self, client, seller, seller2, category):
        pid = make_product(client, seller2, category, stock=5)["product_id"]
        add_to_cart(client, seller, pid, 1)
        oid = checkout(client, seller).json()[0]["order_id"]
        self._kirim(client, seller2, oid)
        r = client.patch(f"/orders/{oid}/complete", headers=seller.headers)
        assert r.status_code == 200 and r.json()["status"] == "selesai"

class TestAksesPesanan:
    def test_detail_pesanan_per_role(self, client, seller, seller2, buyer, buyer2, category, admin_headers):
        _, pesanan = make_order(client, buyer, seller, category)
        url = f"/orders/{pesanan['order_id']}"
        assert client.get(url, headers=buyer.headers).status_code == 200
        assert client.get(url, headers=seller.headers).status_code == 200
        assert client.get(url, headers=admin_headers).status_code == 200
        # orang lain: 404, bukan 403, supaya keberadaan pesanan tidak bocor
        assert client.get(url, headers=buyer2.headers).status_code == 404
        assert client.get(url, headers=seller2.headers).status_code == 404
        assert client.get(url).status_code in (401, 403)

    def test_detail_pesanan_tidak_ada(self, client, buyer):
        assert client.get("/orders/999", headers=buyer.headers).status_code == 404

    def test_riwayat_pembeli_hanya_miliknya(self, client, seller, buyer, buyer2, category):
        make_order(client, buyer, seller, category)
        assert client.get("/orders", headers=buyer.headers).json()["total"] == 1
        assert client.get("/orders", headers=buyer2.headers).json()["total"] == 0

    def test_pesanan_toko_hanya_milik_toko_itu(self, client, seller, seller2, buyer, category):
        make_order(client, buyer, seller, category, name="Milik Siti")
        make_order(client, buyer, seller2, category, name="Milik Andi")
        r = client.get("/orders/store", headers=seller.headers).json()
        assert r["total"] == 1
        assert r["items"][0]["store_name"] == "Toko Siti"

    def test_filter_status_pesanan_toko(self, client, seller, buyer, category):
        _, a = make_order(client, buyer, seller, category, name="A")
        make_order(client, buyer, seller, category, name="B")
        client.patch(f"/orders/{a['order_id']}/status", json={"status": "diproses"}, headers=seller.headers)
        r = client.get("/orders/store", params={"status": "diproses"}, headers=seller.headers).json()
        assert r["total"] == 1
        assert client.get("/orders/store", params={"status": "ngawur"}, headers=seller.headers).status_code == 422

    def test_admin_melihat_semua_pesanan(self, client, seller, seller2, buyer, category, admin_headers):
        make_order(client, buyer, seller, category, name="A")
        make_order(client, buyer, seller2, category, name="B")
        r = client.get("/orders/admin/all", headers=admin_headers).json()
        assert r["total"] == 2
        assert client.get("/orders/admin/all", params={"status": "selesai"}, headers=admin_headers).json()["total"] == 0

    def test_batasan_role_pada_daftar(self, client, seller, buyer, admin_headers):
        assert client.get("/orders", headers=admin_headers).status_code == 403
        assert client.get("/orders/store", headers=buyer.headers).status_code == 403
        assert client.get("/orders/admin/all", headers=seller.headers).status_code == 403
        assert client.get("/orders/admin/all", headers=buyer.headers).status_code == 403