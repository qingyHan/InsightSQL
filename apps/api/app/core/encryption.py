import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet

from app.core.config import get_settings

# 使用 PBKDF2 密钥派生函数，防止低熵密钥被暴力破解
# 固定 salt 确保同一 secret 始终派生出相同密钥（Fernet 需要确定性密钥）
_FERNET_KDF_SALT = b"insightsql-fernet-v1-2026"
_FERNET_KDF_ITERATIONS = 100_000  # OWASP 推荐最低 100,000 次迭代


@lru_cache(maxsize=1)
def _build_fernet() -> Fernet:
    secret = get_settings().app_secret_key.encode("utf-8")
    # 使用 PBKDF2-HMAC-SHA256 派生 256-bit 密钥
    digest = hashlib.pbkdf2_hmac("sha256", secret, _FERNET_KDF_SALT, _FERNET_KDF_ITERATIONS)
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str | None) -> str | None:
    if not value:
        return None
    return _build_fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_secret(value: str | None) -> str | None:
    if not value:
        return None
    return _build_fernet().decrypt(value.encode("utf-8")).decode("utf-8")
