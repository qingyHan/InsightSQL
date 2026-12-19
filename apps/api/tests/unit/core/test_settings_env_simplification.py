"""Settings 环境变量简化测试。

覆盖 env 文件优先级、默认 LLM backend、统一远程 API 配置以及 provider-specific
环境变量别名读取。
不覆盖真实 provider 调用或前端运行时配置展示。
"""

from pathlib import Path

import pytest

from app.core import config as config_module
from app.core.config import Settings


@pytest.fixture(autouse=True)
def clear_runtime_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "INSIGHTSQL_LLM_BACKEND",
        "INSIGHTSQL_API_BASE_URL",
        "INSIGHTSQL_API_MODEL",
        "INSIGHTSQL_API_KEY",
        "INSIGHTSQL_COMPATIBLE_API_BASE_URL",
        "INSIGHTSQL_COMPATIBLE_API_MODEL",
        "INSIGHTSQL_COMPATIBLE_API_KEY",
        "INSIGHTSQL_APP_ENV",
        "INSIGHTSQL_APP_SECRET_KEY",
        "INSIGHTSQL_AUTH_MODE",
        "INSIGHTSQL_TRUSTED_PROXY_AUTH_SECRET",
        "INSIGHTSQL_TRUST_CLIENT_USER_HEADERS",
        "INSIGHTSQL_ALLOW_DEFAULT_ACTOR_FALLBACK",
    ):
        monkeypatch.delenv(key, raising=False)


def test_settings_loads_later_env_file_with_higher_priority(tmp_path: Path) -> None:
    backend_env = tmp_path / "backend.env"
    root_env = tmp_path / "root.env"
    backend_env.write_text("INSIGHTSQL_LLM_BACKEND=heuristic\n", encoding="utf-8")
    root_env.write_text("INSIGHTSQL_LLM_BACKEND=local_api\n", encoding="utf-8")

    settings = Settings(_env_file=(backend_env, root_env))

    assert settings.normalized_llm_backend() == "local_api"


def test_settings_default_env_files_include_repository_root_env() -> None:
    repo_root = Path(__file__).resolve().parents[5]
    env_files = tuple(
        Path(path).resolve() for path in Settings.model_config["env_file"] or ()
    )

    assert config_module.BACKEND_DIR.resolve() == repo_root / "apps" / "api"
    assert config_module.ROOT_DIR.resolve() == repo_root
    assert env_files == (
        repo_root / "apps" / "api" / ".env",
        repo_root / ".env",
    )


def test_project_root_resolution_supports_shallow_container_backend_path() -> None:
    assert config_module._resolve_project_root(
        Path("/app"), configured_root="/workspace"
    ) == Path("/workspace")
    assert config_module._resolve_project_root(
        Path("/app"), configured_root=None
    ) == Path("/app")


def test_settings_default_llm_backend_is_heuristic(tmp_path: Path) -> None:
    settings = Settings(_env_file=tmp_path / "missing.env")

    assert settings.normalized_llm_backend() == "heuristic"


def test_settings_unified_api_profile_reads_new_api_env_keys(tmp_path: Path) -> None:
    env_path = tmp_path / "api.env"
    env_path.write_text(
        "\n".join(
            [
                "INSIGHTSQL_LLM_BACKEND=api",
                "INSIGHTSQL_API_BASE_URL=https://llm.example.com/v1",
                "INSIGHTSQL_API_MODEL=vendor-chat-32k",
                "INSIGHTSQL_API_KEY=test-key",
            ]
        ),
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_path)
    profile = settings.resolve_remote_api_profile()

    assert settings.normalized_llm_backend() == "api"
    assert profile is not None
    assert profile.source == "api"
    assert profile.base_url == "https://llm.example.com/v1"
    assert profile.model == "vendor-chat-32k"
    assert profile.api_key == "test-key"


def test_settings_unified_api_profile_reads_provider_specific_api_env_aliases(tmp_path: Path) -> None:
    env_path = tmp_path / "provider-alias.env"
    env_path.write_text(
        "\n".join(
            [
                "INSIGHTSQL_LLM_BACKEND=compatible_api",
                "INSIGHTSQL_COMPATIBLE_API_BASE_URL=https://provider.example.com/v1",
                "INSIGHTSQL_COMPATIBLE_API_MODEL=provider-chat-model",
                "INSIGHTSQL_COMPATIBLE_API_KEY=provider-key",
            ]
        ),
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_path)
    profile = settings.resolve_remote_api_profile()

    assert settings.normalized_llm_backend() == "api"
    assert profile is not None
    assert profile.source == "api"
    assert profile.base_url == "https://provider.example.com/v1"
    assert profile.model == "provider-chat-model"
    assert profile.api_key == "provider-key"


def test_settings_validate_runtime_rejects_default_secret_and_insecure_auth(
    tmp_path: Path,
) -> None:
    env_path = tmp_path / "production-insecure.env"
    env_path.write_text(
        "\n".join(
            [
                "INSIGHTSQL_APP_ENV=production",
                "INSIGHTSQL_APP_SECRET_KEY=insightsql-dev-secret-key",
                "INSIGHTSQL_TRUST_CLIENT_USER_HEADERS=true",
                "INSIGHTSQL_ALLOW_DEFAULT_ACTOR_FALLBACK=true",
            ]
        ),
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_path)
    with pytest.raises(ValueError) as excinfo:
        settings.validate_runtime()

    message = str(excinfo.value)
    assert "INSIGHTSQL_APP_SECRET_KEY" in message
    assert "INSIGHTSQL_AUTH_MODE=proxy" in message
    assert "INSIGHTSQL_TRUST_CLIENT_USER_HEADERS" in message
    assert "INSIGHTSQL_ALLOW_DEFAULT_ACTOR_FALLBACK" in message


def test_settings_validate_runtime_accepts_proxy_auth_mode(tmp_path: Path) -> None:
    env_path = tmp_path / "production-proxy.env"
    env_path.write_text(
        "\n".join(
            [
                "INSIGHTSQL_APP_ENV=production",
                "INSIGHTSQL_APP_SECRET_KEY=prod-secret",
                "INSIGHTSQL_AUTH_MODE=proxy",
                "INSIGHTSQL_TRUSTED_PROXY_AUTH_SECRET=proxy-shared-secret",
            ]
        ),
        encoding="utf-8",
    )

    Settings(_env_file=env_path).validate_runtime()


def test_settings_validate_runtime_requires_proxy_shared_secret(tmp_path: Path) -> None:
    env_path = tmp_path / "production-missing-proxy-secret.env"
    env_path.write_text(
        "\n".join(
            [
                "INSIGHTSQL_APP_ENV=production",
                "INSIGHTSQL_APP_SECRET_KEY=prod-secret",
                "INSIGHTSQL_AUTH_MODE=proxy",
            ]
        ),
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_path)
    with pytest.raises(ValueError) as excinfo:
        settings.validate_runtime()

    assert "INSIGHTSQL_TRUSTED_PROXY_AUTH_SECRET" in str(excinfo.value)
