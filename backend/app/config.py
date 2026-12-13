from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Chaptarr (Readarr-compatible API)
    chaptarr_url: str = "http://chaptarr:8789"
    chaptarr_api_key: str = ""
    chaptarr_root_folder: str = ""  # blank = first root folder
    chaptarr_quality_profile_id: int = 0  # 0 = first profile
    chaptarr_metadata_profile_id: int = 0  # 0 = first profile

    # Calibre-Web-Automated
    cwa_url: str = "http://calibre-web-automated:8083"
    # Optional service account for library (OPDS) lookups; falls back to the requesting user's session
    cwa_username: str = ""
    cwa_password: str = ""
    # Optional: read CWA's databases directly (mount them read-only)
    calibre_db_path: str = ""  # e.g. /calibre-library/metadata.db
    cwa_app_db_path: str = ""  # e.g. /cwa-config/app.db
    # Address CWA sends Kindle mail from; shown to readers so they can approve it at Amazon.
    # Read from app.db when CWA_APP_DB_PATH is set.
    kindle_sender_email: str = ""
    kindle_format: str = "epub"  # preferred format to send; falls back through azw3, mobi, pdf
    kindle_convert: int = 0  # CWA convert flag (0 = send as-is)

    secret_key: str = "change-me"
    config_dir: str = "/config"
    poll_interval: int = 60
    session_days: int = 30
    cookie_secure: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
