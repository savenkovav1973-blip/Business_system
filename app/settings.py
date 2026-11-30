import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    api_token: str
    base_url: str = "https://test.ooobs.ru/api/v3"
    timeout_seconds: float = 15.0


def get_settings() -> Settings:
    load_dotenv()
    token = os.getenv("API_TOKEN", "").strip()
    if not token:
        raise RuntimeError("API_TOKEN must be set in the environment")
    try:
        timeout = float(os.getenv("API_TIMEOUT_SECONDS", "15"))
    except ValueError as exc:
        raise RuntimeError("API_TIMEOUT_SECONDS must be a number") from exc
    if timeout <= 0:
        raise RuntimeError("API_TIMEOUT_SECONDS must be greater than zero")
    return Settings(api_token=token, timeout_seconds=timeout)
