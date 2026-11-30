"""Unit test fungsi bantu: validasi gambar, rentang tanggal, aturan status, hak akses."""
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from dependencies import require_role
from routers import products
from routers.orders import TRANSITIONS
from routers.reports import _date_conditions


class TestDeteksiGambar:
    def test_jpeg(self):
        assert products._detect_image_ext(b"\xff\xd8\xff\xe0" + b"0" * 20) == ".jpg"

    def test_png(self):
        assert products._detect_image_ext(b"\x89PNG\r\n\x1a\n" + b"0" * 20) == ".png"

    def test_webp(self):
        assert products._detect_image_ext(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == ".webp"

    def test_file_teks_ditolak(self):
        assert products._detect_image_ext(b"ini bukan gambar sama sekali") is None

    def test_file_kosong_ditolak(self):
        assert products._detect_image_ext(b"") is None

    def test_gif_tidak_didukung(self):
        assert products._detect_image_ext(b"GIF89a" + b"0" * 20) is None

    def test_riff_bukan_webp_ditolak(self):
        # RIFF juga dipakai format lain (WAV), harus ditolak
        assert products._detect_image_ext(b"RIFF\x00\x00\x00\x00WAVEfmt ") is None


class TestHapusFileGambar:
    @pytest.fixture
    def folder(self, tmp_path, monkeypatch):
        folder = tmp_path / "uploads" / "products"
        folder.mkdir(parents=True)
        monkeypatch.setattr(products, "UPLOAD_DIR", folder)
        return folder

    def test_menghapus_file_yang_ada(self, folder):
        (folder / "abc.jpg").write_bytes(b"x")
        products._delete_image_file("/uploads/products/abc.jpg")
        assert not (folder / "abc.jpg").exists()

    def test_file_tidak_ada_tidak_error(self, folder):
        products._delete_image_file("/uploads/products/tidak-ada.jpg")

    def test_none_tidak_error(self, folder):
        products._delete_image_file(None)

    def test_jalur_di_luar_folder_upload_diabaikan(self, folder):
        luar = folder.parent / "rahasia.txt"
        luar.write_bytes(b"jangan dihapus")
        products._delete_image_file("/etc/rahasia.txt")
        assert luar.exists()

    def test_path_traversal_tidak_menghapus_file_di_luar(self, folder):
        luar = folder.parent / "rahasia.txt"
        luar.write_bytes(b"jangan dihapus")
        products._delete_image_file("/uploads/products/../rahasia.txt")
        assert luar.exists()


class TestRentangTanggal:
    def test_tanpa_filter(self):
        assert _date_conditions(None, None) == []

    def test_hanya_start(self):
        assert len(_date_conditions(date(2026, 11, 1), None)) == 1

    def test_hanya_end(self):
        assert len(_date_conditions(None, date(2026, 11, 30))) == 1

    def test_start_dan_end(self):
        assert len(_date_conditions(date(2026, 11, 1), date(2026, 11, 30))) == 2

    def test_satu_hari_diperbolehkan(self):
        assert len(_date_conditions(date(2026, 11, 4), date(2026, 11, 4))) == 2

    def test_start_setelah_end_ditolak(self):
        with pytest.raises(HTTPException) as exc:
            _date_conditions(date(2026, 11, 30), date(2026, 11, 1))
        assert exc.value.status_code == 400


class TestAlurStatusPesanan:
    def test_dibayar_boleh_ke_diproses_atau_batal(self):
        assert TRANSITIONS["dibayar"] == {"diproses", "dibatalkan"}

    def test_diproses_boleh_ke_dikirim_atau_batal(self):
        assert TRANSITIONS["diproses"] == {"dikirim", "dibatalkan"}

    def test_tidak_bisa_loncat_dari_dibayar_ke_dikirim(self):
        assert "dikirim" not in TRANSITIONS["dibayar"]

    def test_penjual_tidak_bisa_menyelesaikan_pesanan(self):
        semua_tujuan = set().union(*TRANSITIONS.values())
        assert "selesai" not in semua_tujuan

    @pytest.mark.parametrize("status", ["dikirim", "selesai", "dibatalkan"])
    def test_status_akhir_tidak_punya_peralihan_untuk_penjual(self, status):
        assert TRANSITIONS.get(status, set()) == set()


class TestHakAkses:
    def test_role_sesuai_diterima(self):
        user = SimpleNamespace(role="admin")
        assert require_role("admin")(user=user) is user

    def test_role_lain_ditolak_403(self):
        with pytest.raises(HTTPException) as exc:
            require_role("admin")(user=SimpleNamespace(role="pembeli"))
        assert exc.value.status_code == 403

    def test_beberapa_role_diizinkan(self):
        checker = require_role("penjual", "admin")
        assert checker(user=SimpleNamespace(role="penjual"))
        assert checker(user=SimpleNamespace(role="admin"))
        with pytest.raises(HTTPException):
            checker(user=SimpleNamespace(role="pembeli"))
