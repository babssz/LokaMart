from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    frontend_url: str | None = None  # alamat frontend produksi (untuk CORS)

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()