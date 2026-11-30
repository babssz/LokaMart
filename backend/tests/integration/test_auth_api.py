"""Integration test: registrasi, login, dan identitas pengguna (API + database)."""
import pytest

from tests.integration.helpers import PASSWORD, headers, login, make_user

PEMBELI = {
    "name": "Budi",
    "email": "budi@gmail.com",
    "password": PASSWORD,
    "role": "pembeli",
}


class TestRegistrasi:
    def test_pembeli_berhasil_dan_dibuatkan_keranjang(self, client, sql):
        r = client.post("/auth/register", json=PEMBELI)
        assert r.status_code == 201
        body = r.json()
        assert body["role"] == "pembeli"
        assert body["is_active"] is True
        assert "password" not in body
        assert sql("SELECT COUNT(*) FROM carts WHERE user_id = :u", u=body["user_id"]) == 1

    def test_penjual_berhasil_dan_dibuatkan_toko(self, client, sql):
        r = client.post(
            "/auth/register",
            json={**PEMBELI, "email": "siti@gmail.com", "role": "penjual", "store_name": "Toko Siti"},
        )
        assert r.status_code == 201
        uid = r.json()["user_id"]
        assert sql("SELECT store_name FROM stores WHERE user_id = :u", u=uid) == "Toko Siti"
        assert sql("SELECT COUNT(*) FROM carts WHERE user_id = :u", u=uid) == 0

    def test_penjual_tanpa_nama_toko_ditolak(self, client, sql):
        r = client.post("/auth/register", json={**PEMBELI, "role": "penjual"})
        assert r.status_code == 422
        assert sql("SELECT COUNT(*) FROM users") == 0

    def test_password_disimpan_dalam_bentuk_hash(self, client, sql):
        client.post("/auth/register", json=PEMBELI)
        tersimpan = sql("SELECT password FROM users WHERE email = :e", e=PEMBELI["email"])
        assert tersimpan != PASSWORD
        assert tersimpan.startswith("$2")

    def test_email_ganda_ditolak(self, client):
        client.post("/auth/register", json=PEMBELI)
        r = client.post("/auth/register", json=PEMBELI)
        assert r.status_code == 409

    def test_email_ganda_tidak_peduli_huruf_besar(self, client):
        client.post("/auth/register", json=PEMBELI)
        r = client.post("/auth/register", json={**PEMBELI, "email": "BUDI@Gmail.com"})
        assert r.status_code == 409

    def test_email_disimpan_huruf_kecil(self, client):
        r = client.post("/auth/register", json={**PEMBELI, "email": "BUDI@Gmail.com"})
        assert r.json()["email"] == "budi@gmail.com"

    def test_tidak_bisa_daftar_sebagai_admin(self, client, sql):
        r = client.post("/auth/register", json={**PEMBELI, "role": "admin"})
        assert r.status_code == 422
        assert sql("SELECT COUNT(*) FROM users") == 0

    def test_data_tidak_valid_ditolak(self, client):
        assert client.post("/auth/register", json={**PEMBELI, "email": "bukan-email"}).status_code == 422
        assert client.post("/auth/register", json={**PEMBELI, "password": "123"}).status_code == 422


class TestLogin:
    def test_berhasil_mengembalikan_token_dan_data_user(self, client):
        client.post("/auth/register", json=PEMBELI)
        r = client.post("/auth/login", json={"email": PEMBELI["email"], "password": PASSWORD})
        assert r.status_code == 200
        body = r.json()
        assert body["token_type"] == "bearer"
        assert body["access_token"]
        assert body["user"]["email"] == PEMBELI["email"]
        assert "password" not in body["user"]

    def test_login_tidak_peduli_huruf_besar_email(self, client):
        client.post("/auth/register", json=PEMBELI)
        r = client.post("/auth/login", json={"email": "BUDI@GMAIL.COM", "password": PASSWORD})
        assert r.status_code == 200

    def test_password_salah_ditolak(self, client):
        client.post("/auth/register", json=PEMBELI)
        r = client.post("/auth/login", json={"email": PEMBELI["email"], "password": "salah12345"})
        assert r.status_code == 401

    def test_email_tidak_terdaftar_pesannya_sama_dengan_password_salah(self, client):
        client.post("/auth/register", json=PEMBELI)
        salah_pw = client.post("/auth/login", json={"email": PEMBELI["email"], "password": "salah12345"})
        tak_ada = client.post("/auth/login", json={"email": "hantu@gmail.com", "password": PASSWORD})
        assert tak_ada.status_code == 401
        # pesan sama: penyerang tidak bisa menebak email mana yang terdaftar
        assert tak_ada.json()["detail"] == salah_pw.json()["detail"]

    def test_akun_nonaktif_ditolak(self, client, admin_headers):
        user = make_user(client, "budi@gmail.com", "pembeli")
        client.patch(f"/users/{user.id}/status", json={"is_active": False}, headers=admin_headers)
        r = client.post("/auth/login", json={"email": "budi@gmail.com", "password": PASSWORD})
        assert r.status_code == 403


class TestIdentitas:
    def test_me_dengan_token_valid(self, client):
        user = make_user(client, "budi@gmail.com", "pembeli")
        r = client.get("/auth/me", headers=user.headers)
        assert r.status_code == 200
        assert r.json()["email"] == "budi@gmail.com"

    def test_me_tanpa_token_ditolak(self, client):
        assert client.get("/auth/me").status_code in (401, 403)

    def test_me_dengan_token_ngawur_ditolak(self, client):
        assert client.get("/auth/me", headers=headers("token.ngawur.sekali")).status_code == 401

    def test_token_lama_ditolak_setelah_akun_dinonaktifkan(self, client, admin_headers):
        user = make_user(client, "budi@gmail.com", "pembeli")
        client.patch(f"/users/{user.id}/status", json={"is_active": False}, headers=admin_headers)
        assert client.get("/auth/me", headers=user.headers).status_code == 401

    def test_token_untuk_user_yang_sudah_dihapus_ditolak(self, client, sql):
        from database import engine
        from sqlalchemy import text

        user = make_user(client, "budi@gmail.com", "pembeli")
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM carts"))
            conn.execute(text("DELETE FROM users"))
        assert client.get("/auth/me", headers=user.headers).status_code == 401
