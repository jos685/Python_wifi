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
    secret_key: str
    cookie_secure: bool = False   # set true when you are on HTTPS
    at_username: str = ""
    at_api_key: str = ""
    at_sender_id: str = ""
    at_env: str = "live"
    dev_print_otp: bool = False
    resend_api_key: str = ""
    mail_from: str = ""
    encryption_key: str
    radius_host: str = "127.0.0.1"
    public_base_url: str = "http://localhost:8000"
    private_dir: str = "private_uploads"

    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env")


settings = Settings()