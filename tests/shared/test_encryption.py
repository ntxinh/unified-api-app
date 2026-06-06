from cryptography.fernet import Fernet

from app.shared.encryption import TokenEncryption


def test_encrypt_decrypt_round_trip():
    crypto = TokenEncryption(Fernet.generate_key().decode())
    ciphertext = crypto.encrypt("secret-token")
    assert ciphertext != "secret-token"
    assert crypto.decrypt(ciphertext) == "secret-token"
