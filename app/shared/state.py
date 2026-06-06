from itsdangerous import URLSafeTimedSerializer

STATE_MAX_AGE_SECONDS = 600  # 10 minutes


def sign_state(secret: str, data: dict) -> str:
    return URLSafeTimedSerializer(secret).dumps(data)


def verify_state(secret: str, state: str, max_age: int = STATE_MAX_AGE_SECONDS) -> dict:
    return URLSafeTimedSerializer(secret).loads(state, max_age=max_age)
