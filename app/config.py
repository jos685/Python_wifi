from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # the project root


class Settings(BaseSettings):
    app_name: str = "WiFi Platform"
    database_url: str

    mpesa_env: str = "production"
    mpesa_consumer_key: str = ""
    mpesa_consumer_secret: str = ""
    mpesa_shortcode: str = ""
    mpesa_party_b: str = ""
    mpesa_transaction_type: str = "CustomerBuyGoodsOnline"
    mpesa_passkey: str = ""
    mpesa_callback_base_url: str = ""
    mpesa_callback_secret: str = ""
    ngrok_authtoken: str | None = None
    enable_tunnel: bool = False
    ngrok_domain: str | None = None


    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env")


settings = Settings()