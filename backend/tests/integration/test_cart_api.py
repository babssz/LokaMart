"""Integration test: keranjang belanja."""
from decimal import Decimal

from tests.integration.helpers import add_to_cart, make_product


def test_keranjang_awal_kosong(client, buyer):
    r = client.get("/cart", headers=buyer.headers)
    assert r.status_code == 200
    assert r.json()["items"] == []
    assert Decimal(r.json()["total"]) == 0


def test_keranjang_untuk_pembeli_dan_penjual_bukan_admin(client, seller, admin_headers):
    assert client.get("/cart", headers=seller.headers).status_code == 200
    assert client.get("/cart", headers=admin_headers).status_code == 403
    assert client.get("/cart").status_code in (401, 403)


def test_tambah_item_dan_hitung_total(client, seller, seller2, buyer, category):
    p1 = make_product(client, seller, category, price=100000, stock=10)
    p2 = make_product(client, seller2, category, name="Bakul", price=50000, stock=10)
    add_to_cart(client, buyer, p1["product_id"], 2)
    keranjang = add_to_cart(client, buyer, p2["product_id"], 1)
    assert len(keranjang["items"]) == 2
    assert Decimal(keranjang["total"]) == Decimal("250000")
    item = next(i for i in keranjang["items"] if i["product_id"] == p1["product_id"])
    assert Decimal(item["subtotal"]) == Decimal("200000")
    assert item["store_name"] == "Toko Siti"


def test_produk_yang_sama_menambah_jumlah_bukan_baris_baru(client, seller, buyer, category):
    pid = make_product(client, seller, category, stock=10)["product_id"]
    add_to_cart(client, buyer, pid, 2)
    keranjang = add_to_cart(client, buyer, pid, 3)
    assert len(keranjang["items"]) == 1
    assert keranjang["items"][0]["quantity"] == 5


def test_melebihi_stok_ditolak(client, seller, buyer, category):
    pid = make_product(client, seller, category, stock=3)["product_id"]
    r = client.post("/cart/items", json={"product_id": pid, "quantity": 4}, headers=buyer.headers)
    assert r.status_code == 409
    assert client.get("/cart", headers=buyer.headers).json()["items"] == []


def test_penambahan_berulang_juga_dibatasi_stok(client, seller, buyer, category):
    pid = make_product(client, seller, category, stock=3)["product_id"]
    add_to_cart(client, buyer, pid, 2)
    r = client.post("/cart/items", json={"product_id": pid, "quantity": 2}, headers=buyer.headers)
    assert r.status_code == 409


def test_produk_tidak_ada_atau_disembunyikan_ditolak(client, seller, buyer, category, admin_headers):
    assert client.post("/cart/items", json={"product_id": 999}, headers=buyer.headers).status_code == 404
    pid = make_product(client, seller, category)["product_id"]
    client.patch(f"/products/{pid}/status", json={"status": "disembunyikan"}, headers=admin_headers)
    assert client.post("/cart/items", json={"product_id": pid}, headers=buyer.headers).status_code == 404


def test_jumlah_tidak_valid_ditolak(client, seller, buyer, category):
    pid = make_product(client, seller, category)["product_id"]
    for qty in (0, -2):
        r = client.post("/cart/items", json={"product_id": pid, "quantity": qty}, headers=buyer.headers)
        assert r.status_code == 422


def test_ubah_jumlah_item(client, seller, buyer, category):
    pid = make_product(client, seller, category, stock=10)["product_id"]
    item_id = add_to_cart(client, buyer, pid, 1)["items"][0]["cart_item_id"]
    r = client.patch(f"/cart/items/{item_id}", json={"quantity": 4}, headers=buyer.headers)
    assert r.status_code == 200
    assert r.json()["items"][0]["quantity"] == 4


def test_ubah_jumlah_melebihi_stok_ditolak(client, seller, buyer, category):
    pid = make_product(client, seller, category, stock=3)["product_id"]
    item_id = add_to_cart(client, buyer, pid, 1)["items"][0]["cart_item_id"]
    r = client.patch(f"/cart/items/{item_id}", json={"quantity": 9}, headers=buyer.headers)
    assert r.status_code == 409
    assert client.get("/cart", headers=buyer.headers).json()["items"][0]["quantity"] == 1


def test_hapus_item(client, seller, buyer, category):
    pid = make_product(client, seller, category)["product_id"]
    item_id = add_to_cart(client, buyer, pid)["items"][0]["cart_item_id"]
    r = client.delete(f"/cart/items/{item_id}", headers=buyer.headers)
    assert r.status_code == 200
    assert r.json()["items"] == []


def test_pembeli_lain_tidak_bisa_menyentuh_item_orang(client, seller, buyer, buyer2, category):
    pid = make_product(client, seller, category)["product_id"]
    item_id = add_to_cart(client, buyer, pid)["items"][0]["cart_item_id"]
    assert client.patch(f"/cart/items/{item_id}", json={"quantity": 2}, headers=buyer2.headers).status_code == 404
    assert client.delete(f"/cart/items/{item_id}", headers=buyer2.headers).status_code == 404
    assert client.get("/cart", headers=buyer.headers).json()["items"][0]["quantity"] == 1


def test_keranjang_tiap_pembeli_terpisah(client, seller, buyer, buyer2, category):
    pid = make_product(client, seller, category)["product_id"]
    add_to_cart(client, buyer, pid)
    assert client.get("/cart", headers=buyer2.headers).json()["items"] == []
