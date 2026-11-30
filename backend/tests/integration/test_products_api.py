"""Integration test: kategori dan produk (katalog publik, kelola penjual, moderasi admin)."""
import pytest

from routers import products as products_router
from tests.integration.helpers import (
    add_to_cart,
    make_order,
    make_product,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 200


class TestKategori:
    def test_daftar_kategori_terbuka_untuk_umum(self, client, category):
        r = client.get("/categories")
        assert r.status_code == 200
        assert [c["category_name"] for c in r.json()] == ["Batik & Tenun"]

    def test_hanya_admin_bisa_menambah_kategori(self, client, seller, buyer, admin_headers):
        body = {"category_name": "Kopi"}
        assert client.post("/categories", json=body, headers=seller.headers).status_code == 403
        assert client.post("/categories", json=body, headers=buyer.headers).status_code == 403
        assert client.post("/categories", json=body, headers=admin_headers).status_code == 201

    def test_nama_kategori_tidak_boleh_kembar(self, client, admin_headers, category):
        r = client.post("/categories", json={"category_name": "batik & tenun"}, headers=admin_headers)
        assert r.status_code == 409

    def test_ubah_dan_hapus_kategori(self, client, admin_headers, category):
        r = client.put(f"/categories/{category}", json={"category_name": "Tenun"}, headers=admin_headers)
        assert r.status_code == 200 and r.json()["category_name"] == "Tenun"
        assert client.delete(f"/categories/{category}", headers=admin_headers).status_code == 204
        assert client.get("/categories").json() == []

    def test_kategori_yang_dipakai_produk_tidak_bisa_dihapus(self, client, seller, admin_headers, category):
        make_product(client, seller, category)
        r = client.delete(f"/categories/{category}", headers=admin_headers)
        assert r.status_code == 409
        assert len(client.get("/categories").json()) == 1

    def test_kategori_tidak_ada(self, client, admin_headers):
        assert client.put("/categories/999", json={"category_name": "X"}, headers=admin_headers).status_code == 404
        assert client.delete("/categories/999", headers=admin_headers).status_code == 404


class TestKelolaProduk:
    def test_penjual_menambah_produk(self, client, seller, category):
        r = client.post(
            "/products",
            json={"category_id": category, "product_name": "Kain Batik", "price": 150000, "stock": 5},
            headers=seller.headers,
        )
        assert r.status_code == 201
        body = r.json()
        assert body["store_name"] == "Toko Siti"
        assert body["category_name"] == "Batik & Tenun"
        assert body["status"] == "aktif"
        assert body["image"] is None

    def test_pembeli_dan_tamu_tidak_bisa_menambah_produk(self, client, buyer, category):
        body = {"category_id": category, "product_name": "X", "price": 1000, "stock": 1}
        assert client.post("/products", json=body, headers=buyer.headers).status_code == 403
        assert client.post("/products", json=body).status_code in (401, 403)

    def test_kategori_tidak_ada_ditolak(self, client, seller):
        r = client.post("/products", json={"category_id": 999, "product_name": "X", "price": 1000, "stock": 1}, headers=seller.headers)
        assert r.status_code == 404

    def test_harga_dan_stok_tidak_valid_ditolak(self, client, seller, category):
        base = {"category_id": category, "product_name": "X", "price": 1000, "stock": 1}
        assert client.post("/products", json={**base, "price": 0}, headers=seller.headers).status_code == 422
        assert client.post("/products", json={**base, "stock": -1}, headers=seller.headers).status_code == 422

    def test_penjual_mengubah_info_produknya(self, client, seller, category):
        produk = make_product(client, seller, category)
        r = client.put(
            f"/products/{produk['product_id']}",
            json={"category_id": category, "product_name": "Nama Baru", "price": 200000},
            headers=seller.headers,
        )
        assert r.status_code == 200
        assert r.json()["product_name"] == "Nama Baru"
        assert r.json()["stock"] == produk["stock"]  # stok tidak ikut tertimpa

    def test_ubah_stok(self, client, seller, category):
        produk = make_product(client, seller, category, stock=10)
        r = client.patch(f"/products/{produk['product_id']}/stock", json={"stock": 3}, headers=seller.headers)
        assert r.status_code == 200 and r.json()["stock"] == 3
        r = client.patch(f"/products/{produk['product_id']}/stock", json={"stock": -1}, headers=seller.headers)
        assert r.status_code == 422

    def test_penjual_lain_tidak_bisa_mengubah_atau_menghapus(self, client, seller, seller2, category):
        pid = make_product(client, seller, category)["product_id"]
        body = {"category_id": category, "product_name": "Dibajak", "price": 1}
        assert client.put(f"/products/{pid}", json=body, headers=seller2.headers).status_code == 404
        assert client.patch(f"/products/{pid}/stock", json={"stock": 0}, headers=seller2.headers).status_code == 404
        assert client.delete(f"/products/{pid}", headers=seller2.headers).status_code == 404
        assert client.get(f"/products/{pid}").json()["product_name"] == "Kain Batik"

    def test_hapus_produk(self, client, seller, category):
        pid = make_product(client, seller, category)["product_id"]
        assert client.delete(f"/products/{pid}", headers=seller.headers).status_code == 204
        assert client.get(f"/products/{pid}").status_code == 404

    def test_produk_yang_sudah_dipesan_tidak_bisa_dihapus(self, client, seller, buyer, category):
        produk, _ = make_order(client, buyer, seller, category)
        r = client.delete(f"/products/{produk['product_id']}", headers=seller.headers)
        assert r.status_code == 409

    def test_hapus_produk_ikut_membersihkan_keranjang(self, client, seller, buyer, category, sql):
        pid = make_product(client, seller, category)["product_id"]
        add_to_cart(client, buyer, pid)
        client.delete(f"/products/{pid}", headers=seller.headers)
        assert sql("SELECT COUNT(*) FROM cart_items") == 0

    def test_daftar_produk_milik_sendiri(self, client, seller, seller2, category):
        make_product(client, seller, category, name="Milik Siti")
        make_product(client, seller2, category, name="Milik Andi")
        r = client.get("/products/mine", headers=seller.headers)
        assert [p["product_name"] for p in r.json()["items"]] == ["Milik Siti"]


class TestKatalogPublik:
    def test_daftar_tanpa_login(self, client, seller, category):
        make_product(client, seller, category, name="A")
        make_product(client, seller, category, name="B")
        r = client.get("/products")
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 2
        assert [p["product_name"] for p in body["items"]] == ["B", "A"]  # terbaru dulu

    def test_pencarian_nama_tidak_peduli_huruf_besar(self, client, seller, category):
        make_product(client, seller, category, name="Kain Batik Lontara")
        make_product(client, seller, category, name="Bakul Bambu")
        r = client.get("/products", params={"q": "BATIK"})
        assert [p["product_name"] for p in r.json()["items"]] == ["Kain Batik Lontara"]

    def test_pencarian_tanpa_hasil(self, client, seller, category):
        make_product(client, seller, category)
        r = client.get("/products", params={"q": "tidak-ada"})
        assert r.status_code == 200 and r.json()["total"] == 0 and r.json()["items"] == []

    def test_filter_kategori_dan_toko(self, client, seller, seller2, category, admin_headers):
        kat2 = client.post("/categories", json={"category_name": "Kopi"}, headers=admin_headers).json()["category_id"]
        make_product(client, seller, category, name="Batik")
        make_product(client, seller2, kat2, name="Kopi")
        r = client.get("/products", params={"category_id": kat2})
        assert [p["product_name"] for p in r.json()["items"]] == ["Kopi"]
        r = client.get("/products", params={"store_id": make_product(client, seller, category)["store_id"]})
        assert {p["store_name"] for p in r.json()["items"]} == {"Toko Siti"}

    def test_filter_rentang_harga(self, client, seller, category):
        make_product(client, seller, category, name="Murah", price=50000)
        make_product(client, seller, category, name="Sedang", price=150000)
        make_product(client, seller, category, name="Mahal", price=500000)
        r = client.get("/products", params={"min_price": 100000, "max_price": 200000})
        assert [p["product_name"] for p in r.json()["items"]] == ["Sedang"]

    def test_kombinasi_pencarian_dan_filter(self, client, seller, category):
        make_product(client, seller, category, name="Batik Murah", price=50000)
        make_product(client, seller, category, name="Batik Mahal", price=500000)
        r = client.get("/products", params={"q": "batik", "max_price": 100000})
        assert [p["product_name"] for p in r.json()["items"]] == ["Batik Murah"]

    def test_halaman(self, client, seller, category):
        for i in range(5):
            make_product(client, seller, category, name=f"Produk {i}")
        h1 = client.get("/products", params={"limit": 2, "page": 1}).json()
        h3 = client.get("/products", params={"limit": 2, "page": 3}).json()
        assert h1["total"] == 5 and len(h1["items"]) == 2
        assert len(h3["items"]) == 1

    def test_parameter_halaman_tidak_valid(self, client):
        assert client.get("/products", params={"page": 0}).status_code == 422
        assert client.get("/products", params={"limit": 999}).status_code == 422

    def test_detail_produk(self, client, seller, category):
        produk = make_product(client, seller, category, name="Detail", price=123000)
        r = client.get(f"/products/{produk['product_id']}")
        assert r.status_code == 200
        assert r.json()["product_name"] == "Detail"
        assert r.json()["store_name"] == "Toko Siti"

    def test_detail_produk_tidak_ada(self, client):
        assert client.get("/products/999").status_code == 404


class TestModerasiDanPenjualNonaktif:
    def test_produk_disembunyikan_admin_hilang_dari_katalog(self, client, seller, category, admin_headers):
        pid = make_product(client, seller, category)["product_id"]
        r = client.patch(f"/products/{pid}/status", json={"status": "disembunyikan"}, headers=admin_headers)
        assert r.status_code == 200
        assert client.get("/products").json()["total"] == 0
        assert client.get(f"/products/{pid}").status_code == 404
        # tetap terlihat oleh pemiliknya dan admin
        assert client.get("/products/mine", headers=seller.headers).json()["total"] == 1
        assert client.get("/products/admin/all", headers=admin_headers).json()["total"] == 1
        # dan muncul lagi setelah ditampilkan
        client.patch(f"/products/{pid}/status", json={"status": "aktif"}, headers=admin_headers)
        assert client.get("/products").json()["total"] == 1

    def test_moderasi_hanya_untuk_admin(self, client, seller, category):
        pid = make_product(client, seller, category)["product_id"]
        r = client.patch(f"/products/{pid}/status", json={"status": "disembunyikan"}, headers=seller.headers)
        assert r.status_code == 403

    def test_status_ngawur_ditolak(self, client, seller, category, admin_headers):
        pid = make_product(client, seller, category)["product_id"]
        r = client.patch(f"/products/{pid}/status", json={"status": "dihapus"}, headers=admin_headers)
        assert r.status_code == 422

    def test_filter_status_di_daftar_admin(self, client, seller, category, admin_headers):
        a = make_product(client, seller, category, name="A")["product_id"]
        make_product(client, seller, category, name="B")
        client.patch(f"/products/{a}/status", json={"status": "disembunyikan"}, headers=admin_headers)
        r = client.get("/products/admin/all", params={"status": "disembunyikan"}, headers=admin_headers)
        assert [p["product_name"] for p in r.json()["items"]] == ["A"]

    def test_produk_penjual_nonaktif_hilang_dari_katalog(self, client, seller, category, admin_headers):
        pid = make_product(client, seller, category)["product_id"]
        client.patch(f"/users/{seller.id}/status", json={"is_active": False}, headers=admin_headers)
        assert client.get("/products").json()["total"] == 0
        assert client.get(f"/products/{pid}").status_code == 404
        client.patch(f"/users/{seller.id}/status", json={"is_active": True}, headers=admin_headers)
        assert client.get("/products").json()["total"] == 1


class TestUploadGambar:
    @pytest.fixture(autouse=True)
    def folder_sementara(self, tmp_path, monkeypatch):
        monkeypatch.setattr(products_router, "UPLOAD_DIR", tmp_path)
        self.folder = tmp_path

    def _upload(self, client, pid, owner, data=PNG, nama="foto.png"):
        return client.post(
            f"/products/{pid}/image",
            files={"file": (nama, data, "image/png")},
            headers=owner.headers,
        )

    def test_upload_gambar_valid(self, client, seller, category):
        pid = make_product(client, seller, category)["product_id"]
        r = self._upload(client, pid, seller)
        assert r.status_code == 200
        path = r.json()["image"]
        assert path.startswith("/uploads/products/") and path.endswith(".png")
        assert (self.folder / path.rsplit("/", 1)[1]).exists()

    def test_upload_ulang_mengganti_dan_menghapus_gambar_lama(self, client, seller, category):
        pid = make_product(client, seller, category)["product_id"]
        lama = self._upload(client, pid, seller).json()["image"].rsplit("/", 1)[1]
        baru = self._upload(client, pid, seller).json()["image"].rsplit("/", 1)[1]
        assert lama != baru
        assert not (self.folder / lama).exists()
        assert (self.folder / baru).exists()

    def test_file_palsu_ditolak_walau_namanya_jpg(self, client, seller, category):
        pid = make_product(client, seller, category)["product_id"]
        r = self._upload(client, pid, seller, data=b"ini bukan gambar", nama="palsu.jpg")
        assert r.status_code == 400
        assert list(self.folder.iterdir()) == []

    def test_gambar_terlalu_besar_ditolak(self, client, seller, category):
        pid = make_product(client, seller, category)["product_id"]
        besar = b"\xff\xd8\xff" + b"0" * (2 * 1024 * 1024 + 10)
        r = self._upload(client, pid, seller, data=besar, nama="besar.jpg")
        assert r.status_code == 413

    def test_penjual_lain_dan_pembeli_ditolak(self, client, seller, seller2, buyer, category):
        pid = make_product(client, seller, category)["product_id"]
        assert self._upload(client, pid, seller2).status_code == 404
        assert self._upload(client, pid, buyer).status_code == 403

    def test_hapus_produk_menghapus_file_gambarnya(self, client, seller, category):
        pid = make_product(client, seller, category)["product_id"]
        nama = self._upload(client, pid, seller).json()["image"].rsplit("/", 1)[1]
        client.delete(f"/products/{pid}", headers=seller.headers)
        assert not (self.folder / nama).exists()
