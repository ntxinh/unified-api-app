from cryptography.fernet import Fernet


class TokenEncryption:
    def __init__(self, key: str):
        self.fernet = Fernet(key.encode())

    def __repr__(self) -> str:
        return "<TokenEncryption>"

    def encrypt(self, data: str) -> str:
        return self.fernet.encrypt(data.encode()).decode()

    def decrypt(self, token: str) -> str:
        # Raises cryptography.fernet.InvalidToken if token is invalid or key is wrong.
        return self.fernet.decrypt(token.encode()).decode()
