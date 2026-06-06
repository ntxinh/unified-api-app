import pytest
from itsdangerous import BadSignature

from app.shared.state import sign_state, verify_state


def test_sign_and_verify_round_trip():
    data = {"app_id": "a1", "external_user_id": "u1", "nonce": "n1"}
    state = sign_state("secret", data)
    assert verify_state("secret", state) == data


def test_tampered_state_rejected():
    state = sign_state("secret", {"app_id": "a1"})
    with pytest.raises(BadSignature):
        verify_state("secret", state + "x")
