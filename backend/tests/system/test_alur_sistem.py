"""System test: skenario utuh dari sudut pandang pengguna, lintas modul dan lintas role.

Beda dengan integration test (satu modul per tes), tiap tes di sini mengikuti satu
cerita lengkap: pendaftaran, belanja, pesanan, pengiriman, sampai laporan.
"""
import threading
from decimal import Decimal

from fastapi.testclient import TestClient

from main import app
from routers import products as products_router
from tests.integration.helpers import (
    add_to_cart,
    checkout,
    headers,
    login,
    make_product,
    make_user,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 200


def stok(client, pid):
    return client.get(f"/products/{pid}").json()["stock"]


def test_skenario_1_belanja_sampai_pesanan_selesai_dan_masuk_laporan(
    client, admin_headers, tmp_path, monkeypatch
):
    """Alur utama LokaMart dari pendaftaran sampai laporan (semua role terlibat)."""
    monkeypatch.setattr(products_router, "UPLOAD_DIR", tmp_path)

    # --- Admin menyiapkan kategori
    kat = client.post("/categories", json={"category_name": "Batik & Tenun"}, headers=admin_headers)
    assert kat.status_code == 201
    kategori_id = kat.json()["category_id"]

    # --- Penjual daftar, punya toko, menambah produk lengkap dengan foto
    penjual = make_user(client, "siti@gmail.com", "penjual", store_name="Toko Siti")
    produk = make_product(client, penjual, kategori_id, name="Kain Batik Lontara", price=485000, stock=10)
    foto = client.post(
        f"/products/{produk['product_id']}/image",
        files={"file": ("foto.png", PNG, "image/png")},
        headers=penjual.headers,
    )
    assert foto.status_code == 200 and foto.json()["image"]

    # --- Pembeli daftar, mencari produk, melihat detail
    pembeli = make_user(client, "budi@gmail.com", "pembeli")
    hasil = client.get("/products", params={"q": "batik"}).json()
    assert [p["product_name"] for p in hasil["items"]] == ["Kain Batik Lontara"]
    detail = client.get(f"/products/{produk['product_id']}").json()
    assert detail["store_name"] == "Toko Siti" and detail["stock"] == 10

    # --- Pembeli memasukkan ke keranjang dan checkout
    keranjang = add_to_cart(client, pembeli, produk["product_id"], 2)
    assert Decimal(keranjang["total"]) == Decimal("970000")
    r = checkout(client, pembeli, "transfer_bank")
    assert r.status_code == 201
    pesanan = r.json()[0]
    oid = pesanan["order_id"]
    assert pesanan["status"] == "dibayar"
    assert Decimal(pesanan["total_amount"]) == Decimal("970000")
    assert stok(client, produk["product_id"]) == 8
    assert client.get("/cart", headers=pembeli.headers).json()["items"] == []

    # --- Penjual melihat pesanan masuk, memproses, lalu mengirim
    masuk = client.get("/orders/store", headers=penjual.headers).json()
    assert masuk["total"] == 1 and masuk["items"][0]["order_id"] == oid
    for status in ("diproses", "dikirim"):
        r = client.patch(f"/orders/{oid}/status", json={"status": status}, headers=penjual.headers)
        assert r.status_code == 200 and r.json()["status"] == status

    # --- Pembeli melihat statusnya, lalu mengonfirmasi pesanan diterima
    riwayat = client.get("/orders", headers=pembeli.headers).json()
    assert riwayat["items"][0]["status"] == "dikirim"
    r = client.patch(f"/orders/{oid}/complete", headers=pembeli.headers)
    assert r.status_code == 200 and r.json()["status"] == "selesai"

    # --- Penjual melihat laporan penjualannya
    lap = client.get("/reports/sales", headers=penjual.headers).json()
    assert lap["total_orders"] == 1
    assert Decimal(lap["total_revenue"]) == Decimal("970000")
    assert lap["total_items_sold"] == 2
    assert lap["top_products"][0]["product_name"] == "Kain Batik Lontara"

    # --- Admin memantau pesanan dan laporan transaksi
    pantau = client.get("/orders/admin/all", params={"status": "selesai"}, headers=admin_headers).json()
    assert pantau["total"] == 1
    trx = client.get("/reports/transactions", headers=admin_headers).json()
    assert Decimal(trx["total_revenue"]) == Decimal("970000")
    assert trx["by_store"][0]["store_name"] == "Toko Siti"
    assert trx["by_payment_method"][0]["payment_method"] == "transfer_bank"


def test_skenario_2_pesanan_dibatalkan_stok_dan_laporan_konsisten(
    client, seller, buyer, category, admin_headers
):
    produk = make_product(client, seller, category, price=100000, stock=5)
    pid = produk["product_id"]
    add_to_cart(client, buyer, pid, 3)
    oid = checkout(client, buyer).json()[0]["order_id"]
    assert stok(client, pid) == 2

    r = client.patch(f"/orders/{oid}/status", json={"status": "dibatalkan"}, headers=seller.headers)
    assert r.status_code == 200

    # stok kembali, pembeli melihat status dan pengembalian dana
    assert stok(client, pid) == 5
    detail = client.get(f"/orders/{oid}", headers=buyer.headers).json()
    assert detail["status"] == "dibatalkan"
    assert detail["payment"]["payment_status"] == "dikembalikan"

    # pesanan batal tidak dihitung sebagai penjualan, tapi tetap tercatat per status
    lap = client.get("/reports/sales", headers=seller.headers).json()
    assert lap["total_orders"] == 0 and Decimal(lap["total_revenue"]) == 0
    assert lap["orders_by_status"] == {"dibatalkan": 1}
    assert client.get("/reports/transactions", headers=admin_headers).json()["total_orders"] == 0

    # pembeli bisa langsung belanja lagi
    add_to_cart(client, buyer, pid, 5)
    assert checkout(client, buyer).status_code == 201
    assert stok(client, pid) == 0


def test_skenario_3_satu_keranjang_tiga_toko_dengan_nasib_berbeda(
    client, buyer, category, admin_headers
):
    toko = [make_user(client, f"penjual{i}@gmail.com", "penjual", store_name=f"Toko {i}") for i in (1, 2, 3)]
    harga = [100000, 50000, 25000]
    produk = [
        make_product(client, t, category, name=f"Produk {i}", price=h, stock=10)
        for i, (t, h) in enumerate(zip(toko, harga), start=1)
    ]
    for p in produk:
        add_to_cart(client, buyer, p["product_id"], 2)

    pesanan = checkout(client, buyer).json()
    assert len(pesanan) == 3
    per_toko = {o["store_name"]: o["order_id"] for o in pesanan}

    # Toko 1 menyelesaikan seluruh alur, Toko 2 membatalkan, Toko 3 berhenti di dibayar
    o1 = per_toko["Toko 1"]
    for status in ("diproses", "dikirim"):
        client.patch(f"/orders/{o1}/status", json={"status": status}, headers=toko[0].headers)
    client.patch(f"/orders/{o1}/complete", headers=buyer.headers)
    client.patch(f"/orders/{per_toko['Toko 2']}/status", json={"status": "dibatalkan"}, headers=toko[1].headers)

    status_akhir = {o["store_name"]: o["status"] for o in client.get("/orders", headers=buyer.headers).json()["items"]}
    assert status_akhir == {"Toko 1": "selesai", "Toko 2": "dibatalkan", "Toko 3": "dibayar"}

    # stok: Toko 1 dan 3 berkurang 2, Toko 2 kembali penuh
    assert [stok(client, p["product_id"]) for p in produk] == [8, 10, 8]

    # laporan admin: hanya Toko 1 dan Toko 3 (200.000 + 50.000)
    trx = client.get("/reports/transactions", headers=admin_headers).json()
    assert trx["total_orders"] == 2
    assert Decimal(trx["total_revenue"]) == Decimal("250000")
    assert {s["store_name"] for s in trx["by_store"]} == {"Toko 1", "Toko 3"}
    assert trx["orders_by_status"] == {"selesai": 1, "dibatalkan": 1, "dibayar": 1}


def test_skenario_4_moderasi_dan_penonaktifan_di_tengah_belanja(
    client, seller, buyer, category, admin_headers
):
    pid = make_product(client, seller, category, stock=5)["product_id"]
    add_to_cart(client, buyer, pid, 1)

    # admin menyembunyikan produk: hilang dari katalog dan checkout ditolak
    client.patch(f"/products/{pid}/status", json={"status": "disembunyikan"}, headers=admin_headers)
    assert client.get("/products").json()["total"] == 0
    assert checkout(client, buyer).status_code == 409
    assert len(client.get("/cart", headers=buyer.headers).json()["items"]) == 1  # keranjang utuh

    # produk ditampilkan lagi: checkout berhasil
    client.patch(f"/products/{pid}/status", json={"status": "aktif"}, headers=admin_headers)
    assert checkout(client, buyer).status_code == 201

    # admin menonaktifkan penjual: tidak bisa login, produknya hilang dari katalog
    client.patch(f"/users/{seller.id}/status", json={"is_active": False}, headers=admin_headers)
    assert client.post("/auth/login", json={"email": seller.email, "password": "rahasia123"}).status_code == 403
    assert client.get("/products").json()["total"] == 0
    client.patch(f"/users/{seller.id}/status", json={"is_active": True}, headers=admin_headers)
    assert client.get("/products").json()["total"] == 1


def test_skenario_5_dua_pembeli_berebut_stok_terakhir(client, seller, buyer, buyer2, category, sql):
    pid = make_product(client, seller, category, stock=1)["product_id"]
    add_to_cart(client, buyer, pid, 1)
    add_to_cart(client, buyer2, pid, 1)  # sama-sama lolos: stok masih 1

    assert checkout(client, buyer).status_code == 201
    r = checkout(client, buyer2)
    assert r.status_code == 409 and "Stok" in r.json()["detail"]

    assert stok(client, pid) == 0
    assert sql("SELECT COUNT(*) FROM orders") == 1
    assert len(client.get("/cart", headers=buyer2.headers).json()["items"]) == 1


def test_skenario_6_checkout_bersamaan_stok_tidak_bisa_terjual_dua_kali(
    client, seller, buyer, buyer2, category, sql
):
    pid = make_product(client, seller, category, stock=1)["product_id"]
    add_to_cart(client, buyer, pid, 1)
    add_to_cart(client, buyer2, pid, 1)

    hasil = []
    aba_aba = threading.Barrier(2)

    def beli(pembeli):
        klien = TestClient(app)  # klien terpisah per thread
        aba_aba.wait()  # kedua pembeli menekan "bayar" bersamaan
        r = klien.post("/orders/checkout", json={"payment_method": "e_wallet"}, headers=pembeli.headers)
        hasil.append(r.status_code)

    threads = [threading.Thread(target=beli, args=(p,)) for p in (buyer, buyer2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(hasil) == [201, 409]  # tepat satu yang berhasil
    assert stok(client, pid) == 0  # stok tidak pernah negatif
    assert sql("SELECT COUNT(*) FROM orders") == 1
