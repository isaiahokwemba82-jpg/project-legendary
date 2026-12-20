from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    telegram_bot_token: str
    database_url: str

    football_api_key: str | None = None
    odds_api_key: str | None = None
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"

    cache_ttl_hours: int = 6
    default_bankroll: float = 1000.0
    kelly_fraction: float = 0.25
    max_stake_pct: float = 0.03
    daily_limit_pct: float = 0.08
    weekly_limit_pct: float = 0.20
    monthly_limit_pct: float = 0.40


settings = Settings()
