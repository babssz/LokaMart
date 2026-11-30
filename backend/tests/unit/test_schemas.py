"""Unit test validasi data masuk (schemas.py)."""
import pytest
from pydantic import ValidationError

from schemas import (
    CartItemAdd,
    CartItemUpdate,
    CheckoutRequest,
    LoginRequest,
    OrderStatusUpdate,
    PasswordChange,
    ProductCreate,
    ProductStatusUpdate,
    RegisterRequest,
    StockUpdate,
)

REGISTER_OK = {
    "name": "Budi",
    "email": "budi@gmail.com",
    "password": "rahasia123",
    "role": "pembeli",
}


class TestRegisterRequest:
    def test_data_valid(self):
        data = RegisterRequest(**REGISTER_OK)
        assert data.role == "pembeli"

    @pytest.mark.parametrize("email", ["bukan-email", "budi@", "@gmail.com", ""])
    def test_email_tidak_valid(self, email):
        with pytest.raises(ValidationError):
            RegisterRequest(**{**REGISTER_OK, "email": email})

    def test_password_terlalu_pendek(self):
        with pytest.raises(ValidationError):
            RegisterRequest(**{**REGISTER_OK, "password": "12345"})

    def test_password_terlalu_panjang(self):
        # batas 72 karakter mengikuti batas bcrypt
        with pytest.raises(ValidationError):
            RegisterRequest(**{**REGISTER_OK, "password": "a" * 73})

    def test_password_tepat_batas_diterima(self):
        assert RegisterRequest(**{**REGISTER_OK, "password": "a" * 72})
        assert RegisterRequest(**{**REGISTER_OK, "password": "a" * 6})

    def test_admin_tidak_bisa_daftar_sendiri(self):
        with pytest.raises(ValidationError):
            RegisterRequest(**{**REGISTER_OK, "role": "admin"})

    def test_nama_kosong_ditolak(self):
        with pytest.raises(ValidationError):
            RegisterRequest(**{**REGISTER_OK, "name": ""})

    def test_nama_terlalu_panjang_ditolak(self):
        with pytest.raises(ValidationError):
            RegisterRequest(**{**REGISTER_OK, "name": "a" * 101})


class TestLoginRequest:
    def test_data_valid(self):
        assert LoginRequest(email="budi@gmail.com", password="x")

    def test_email_tidak_valid(self):
        with pytest.raises(ValidationError):
            LoginRequest(email="budi", password="x")


class TestProductCreate:
    BASE = {"category_id": 1, "product_name": "Kain Batik", "price": 150000, "stock": 5}

    def test_data_valid(self):
        assert ProductCreate(**self.BASE)

    @pytest.mark.parametrize("price", [0, -1, -150000])
    def test_harga_harus_lebih_dari_nol(self, price):
        with pytest.raises(ValidationError):
            ProductCreate(**{**self.BASE, "price": price})

    def test_harga_maksimal_dua_desimal(self):
        with pytest.raises(ValidationError):
            ProductCreate(**{**self.BASE, "price": "1500.123"})

    def test_stok_tidak_boleh_negatif(self):
        with pytest.raises(ValidationError):
            ProductCreate(**{**self.BASE, "stock": -1})

    def test_stok_nol_diperbolehkan(self):
        assert ProductCreate(**{**self.BASE, "stock": 0}).stock == 0

    def test_nama_kosong_ditolak(self):
        with pytest.raises(ValidationError):
            ProductCreate(**{**self.BASE, "product_name": ""})

    def test_gambar_tidak_bisa_diisi_lewat_form_produk(self):
        # gambar hanya lewat endpoint upload, kolom image diabaikan
        data = ProductCreate(**{**self.BASE, "image": "/uploads/products/milik-toko-lain.jpg"})
        assert "image" not in data.model_dump()


class TestStatusDanStok:
    def test_stock_update_negatif_ditolak(self):
        with pytest.raises(ValidationError):
            StockUpdate(stock=-5)

    def test_status_produk_hanya_aktif_atau_disembunyikan(self):
        assert ProductStatusUpdate(status="aktif")
        assert ProductStatusUpdate(status="disembunyikan")
        with pytest.raises(ValidationError):
            ProductStatusUpdate(status="dihapus")


class TestKeranjang:
    def test_jumlah_default_satu(self):
        assert CartItemAdd(product_id=1).quantity == 1

    @pytest.mark.parametrize("qty", [0, -1])
    def test_jumlah_minimal_satu(self, qty):
        with pytest.raises(ValidationError):
            CartItemAdd(product_id=1, quantity=qty)
        with pytest.raises(ValidationError):
            CartItemUpdate(quantity=qty)


class TestPesanan:
    def test_metode_pembayaran_valid(self):
        assert CheckoutRequest(payment_method="transfer_bank")
        assert CheckoutRequest(payment_method="e_wallet")

    def test_metode_pembayaran_tidak_dikenal(self):
        with pytest.raises(ValidationError):
            CheckoutRequest(payment_method="bitcoin")

    def test_penjual_tidak_bisa_mengirim_status_selesai(self):
        # "selesai" hanya boleh dilakukan pembeli lewat endpoint /complete
        with pytest.raises(ValidationError):
            OrderStatusUpdate(status="selesai")

    @pytest.mark.parametrize("status", ["diproses", "dikirim", "dibatalkan"])
    def test_status_yang_boleh_dikirim_penjual(self, status):
        assert OrderStatusUpdate(status=status).status == status

    def test_status_ngawur_ditolak(self):
        with pytest.raises(ValidationError):
            OrderStatusUpdate(status="terbang")


class TestPasswordChange:
    def test_password_baru_terlalu_pendek(self):
        with pytest.raises(ValidationError):
            PasswordChange(old_password="lama123", new_password="123")

    def test_data_valid(self):
        assert PasswordChange(old_password="lama123", new_password="baru12345")
