"""Unit test modul security.py: hash password dan token JWT."""
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from config import settings
from security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


class TestPassword:
    def test_hash_bukan_teks_asli(self):
        hashed = hash_password("rahasia123")
        assert hashed != "rahasia123"
        assert hashed.startswith("$2")  # format bcrypt

    def test_hash_berbeda_setiap_kali_karena_salt(self):
        assert hash_password("rahasia123") != hash_password("rahasia123")

    def test_verify_password_benar(self):
        hashed = hash_password("rahasia123")
        assert verify_password("rahasia123", hashed) is True

    def test_verify_password_salah(self):
        hashed = hash_password("rahasia123")
        assert verify_password("salah123", hashed) is False

    def test_verify_password_membedakan_huruf_besar_kecil(self):
        hashed = hash_password("rahasia123")
        assert verify_password("Rahasia123", hashed) is False


class TestToken:
    def test_token_berisi_user_id_dan_role(self):
        token = create_access_token(user_id=7, role="penjual")
        payload = decode_access_token(token)
        assert payload["sub"] == "7"
        assert payload["role"] == "penjual"
        assert "exp" in payload

    def test_token_kedaluwarsa_ditolak(self, monkeypatch):
        monkeypatch.setattr(settings, "access_token_expire_minutes", -1)
        token = create_access_token(user_id=1, role="pembeli")
        with pytest.raises(jwt.ExpiredSignatureError):
            decode_access_token(token)

    def test_masa_berlaku_sesuai_pengaturan(self):
        token = create_access_token(user_id=1, role="pembeli")
        exp = datetime.fromtimestamp(decode_access_token(token)["exp"], tz=timezone.utc)
        sisa = exp - datetime.now(timezone.utc)
        assert timedelta(minutes=settings.access_token_expire_minutes - 1) < sisa
        assert sisa <= timedelta(minutes=settings.access_token_expire_minutes)

    def test_token_dengan_kunci_lain_ditolak(self):
        palsu = jwt.encode({"sub": "1", "role": "admin"}, "kunci-palsu", algorithm="HS256")
        with pytest.raises(jwt.InvalidSignatureError):
            decode_access_token(palsu)

    def test_token_rusak_ditolak(self):
        with pytest.raises(jwt.PyJWTError):
            decode_access_token("bukan.token.valid")

    def test_token_tanpa_tanda_tangan_ditolak(self):
        # serangan klasik: algoritma "none" supaya tanpa tanda tangan
        tanpa_ttd = jwt.encode({"sub": "1", "role": "admin"}, None, algorithm="none")
        with pytest.raises(jwt.PyJWTError):
            decode_access_token(tanpa_ttd)

    def test_token_dimodifikasi_ditolak(self):
        token = create_access_token(user_id=1, role="pembeli")
        header, payload, signature = token.split(".")
        rusak = f"{header}.{payload}x.{signature}"
        with pytest.raises(jwt.PyJWTError):
            decode_access_token(rusak)
