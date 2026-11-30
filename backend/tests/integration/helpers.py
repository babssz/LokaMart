"""Fungsi bantu untuk integration test (membuat akun, produk, pesanan lewat API)."""
from types import SimpleNamespace

PASSWORD = "rahasia123"


def headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def login(client, email: str, password: str = PASSWORD) -> str:
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def make_user(client, email: str, role: str, store_name: str | None = None):
    body = {
        "name": email.split("@")[0].title(),
        "email": email,
        "password": PASSWORD,
        "role": role,
    }
    if store_name:
        body["store_name"] = store_name
    r = client.post("/auth/register", json=body)
    assert r.status_code == 201, r.text
    token = login(client, email)
    return SimpleNamespace(email=email, id=r.json()["user_id"], headers=headers(token))


def make_product(client, owner, category_id: int, name="Kain Batik", price=150000, stock=10):
    r = client.post(
        "/products",
        json={
            "category_id": category_id,
            "product_name": name,
            "description": "Produk uji",
            "price": price,
            "stock": stock,
        },
        headers=owner.headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


def add_to_cart(client, buyer, product_id: int, quantity: int = 1):
    r = client.post(
        "/cart/items",
        json={"product_id": product_id, "quantity": quantity},
        headers=buyer.headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


def checkout(client, buyer, method: str = "e_wallet"):
    return client.post(
        "/orders/checkout", json={"payment_method": method}, headers=buyer.headers
    )


def make_order(client, buyer, seller, category_id, price=100000, stock=10, qty=2, name="Kain Batik"):
    """Satu pesanan lengkap dari satu toko. Balikin (produk, pesanan)."""
    product = make_product(client, seller, category_id, name=name, price=price, stock=stock)
    add_to_cart(client, buyer, product["product_id"], qty)
    r = checkout(client, buyer)
    assert r.status_code == 201, r.text
    return product, r.json()[0]
