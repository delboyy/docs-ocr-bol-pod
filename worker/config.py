from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    DATABASE_URL: str
    REDIS_URL: str

    STORAGE_BACKEND: str = "s3"
    STORAGE_LOCAL_PATH: str = "/app/storage"
    S3_ENDPOINT_URL: str = ""
    S3_BUCKET: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_REGION: str = "auto"
    S3_FORCE_PATH_STYLE: bool = True
    STORE_INTERMEDIATE_ARTIFACTS: bool = True
    INTERMEDIATE_RETENTION_DAYS: int = 30

    LLM_PROVIDER: str = "openai"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "gpt-4o-mini"

    EXTRACTOR_BACKEND: str = "docling"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = WorkerSettings()
