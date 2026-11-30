from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import ValidationError

from dependencies import get_current_user, require_role
from models import CartItem, Order, OrderItem, Product, Store, User
from routers.orders import TRANSITIONS
from schemas import (
    CartItemAdd,
    CheckoutRequest,
    OrderStatusUpdate,
    ProductCreate,
    RegisterRequest,
    StockUpdate,
)
from security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_order_transitions_rules():
    from routers.orders import TRANSITIONS

    assert TRANSITIONS["dibayar"] == {"diproses", "dibatalkan"}
    assert TRANSITIONS["diproses"] == {"dikirim", "dibatalkan"}
    assert "dikirim" not in TRANSITIONS
    assert "selesai" not in set().union(*TRANSITIONS.values())


@pytest.mark.parametrize(
    ("price", "qty", "expected"),
    [
        (Decimal("25000.00"), 2, Decimal("50000.00")),
        (Decimal("12500.50"), 4, Decimal("50002.00")),
        (Decimal("99000.00"), 1, Decimal("99000.00")),
    ],
)
def test_subtotal_decimal_calculation(price, qty, expected):
    assert price * qty == expected


def test_register_request_valid_and_invalid():
    valid = RegisterRequest(
        name="Aisyah Salsabila",
        email="aisyah@example.com",
        password="password123",
        role="pembeli",
    )
    assert valid.role == "pembeli"

    with pytest.raises(ValidationError):
        RegisterRequest(
            name="Aisyah",
            email="bukan-email",
            password="123",
            role="admin",
        )


def test_product_and_stock_schemas_validation():
    prod = ProductCreate(
        category_id=1,
        product_name="Kopi Bubuk Toraja",
        price=Decimal("45000.00"),
        stock=10,
    )
    assert prod.price == Decimal("45000.00")
    assert prod.stock == 10

    with pytest.raises(ValidationError):
        ProductCreate(
            category_id=1,
            product_name="Produk Invalid",
            price=Decimal("0.00"),
            stock=-1,
        )

    with pytest.raises(ValidationError):
        StockUpdate(stock=-5)


def test_cart_checkout_and_status_schemas():
    item = CartItemAdd(product_id=1, quantity=2)
    assert item.quantity == 2

    with pytest.raises(ValidationError):
        CartItemAdd(product_id=1, quantity=0)

    checkout = CheckoutRequest(payment_method="COD")
    assert checkout.payment_method == "COD"

    status_upd = OrderStatusUpdate(status="dikirim")
    assert status_upd.status == "dikirim"

    with pytest.raises(ValidationError):
        OrderStatusUpdate(status="status_asal")


def test_models_table_names_and_defaults():
    assert User.__tablename__ == "users"
    assert Store.__tablename__ == "stores"
    assert Product.__tablename__ == "products"
    assert CartItem.__tablename__ == "cart_items"
    assert Order.__tablename__ == "orders"
    assert OrderItem.__tablename__ == "order_items"
    default_status = (
        Order.status.default.arg
        if Order.status.default is not None
        else Order.status.server_default.arg
    )
    assert default_status == "menunggu_pembayaran"


def test_password_hash_and_verify():
    raw = "rahasia123"
    hashed = hash_password(raw)
    assert hashed != raw
    assert verify_password(raw, hashed) is True
    assert verify_password("salah123", hashed) is False


def test_jwt_create_and_decode_token():
    token = create_access_token(user_id=7, role="pembeli")
    payload = decode_access_token(token)
    assert payload["sub"] == "7"
    assert payload["role"] == "pembeli"


def test_get_current_user_unit():
    creds = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=create_access_token(user_id=10, role="penjual"),
    )
    mock_user = SimpleNamespace(user_id=10, role="penjual", is_active=True)
    db = MagicMock()
    db.get.return_value = mock_user

    result = get_current_user(credentials=creds, db=db)
    assert result.user_id == 10
    db.get.assert_called_once_with(User, 10)

    # Kasus user nonaktif -> 401
    inactive_user = SimpleNamespace(user_id=10, role="penjual", is_active=False)
    db.get.return_value = inactive_user
    with pytest.raises(HTTPException) as exc:
        get_current_user(credentials=creds, db=db)
    assert exc.value.status_code == 401

    # Kasus token tidak valid -> 401
    bad_creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token.rusak.nih")
    with pytest.raises(HTTPException) as exc_bad:
        get_current_user(credentials=bad_creds, db=db)
    assert exc_bad.value.status_code == 401


def test_require_role_unit():
    checker = require_role("penjual", "admin")

    allowed_user = SimpleNamespace(user_id=1, role="penjual", is_active=True)
    assert checker(user=allowed_user) == allowed_user

    forbidden_user = SimpleNamespace(user_id=2, role="pembeli", is_active=True)
    with pytest.raises(HTTPException) as exc:
        checker(user=forbidden_user)
    assert exc.value.status_code == 403