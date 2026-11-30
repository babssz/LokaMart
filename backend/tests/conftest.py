"""Konfigurasi bersama untuk seluruh tes.

Variabel lingkungan diatur SEBELUM aplikasi diimpor. Dengan begitu tes tidak
pernah memakai database pengembangan (lokamart) maupun SECRET_KEY yang asli.

Isi PASSWORD di bawah (atau set variabel lingkungan TEST_DATABASE_URL) sesuai
password PostgreSQL di laptopmu. Unit test tidak benar-benar menyambung ke
database, tapi integration test (langkah berikutnya) membutuhkannya.
"""
import os

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg2://postgres:123456@localhost:5432/lokamart_test",
)

os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["SECRET_KEY"] = "kunci-rahasia-khusus-testing"
