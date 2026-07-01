import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    app_name: str = "Sentinel Machina API"
    host: str = os.getenv("HOST", "0.0.0.0")
    port: int = _int("PORT", 6000)
    default_device_uid: str = os.getenv("DEFAULT_DEVICE_UID", "ESP32-DEMO-001")
    max_memory_samples: int = _int("MAX_MEMORY_SAMPLES", 1024)

    db_host: str = os.getenv("DB_HOST", "localhost")
    db_port: int = _int("DB_PORT", 3306)
    db_user: str = os.getenv("DB_USER", "iot_user")
    db_password: str = os.getenv("DB_PASSWORD", "")
    db_name: str = os.getenv("DB_NAME", "predictive_maintenance")
    db_pool_size: int = _int("DB_POOL_SIZE", 10)

    mqtt_enabled: bool = _bool("MQTT_ENABLED", True)
    mqtt_host: str = os.getenv("MQTT_HOST", "localhost")
    mqtt_port: int = _int("MQTT_PORT", 1883)
    mqtt_username: str = os.getenv("MQTT_USERNAME", "")
    mqtt_password: str = os.getenv("MQTT_PASSWORD", "")
    mqtt_client_id: str = os.getenv("MQTT_CLIENT_ID", "sentinel-machina-fastapi")
    mqtt_topics_raw: str = os.getenv("MQTT_TOPICS", "iot/esp32/+/data,iot/esp32/data")
    mqtt_publish_topic_template: str = os.getenv(
        "MQTT_PUBLISH_TOPIC_TEMPLATE",
        "iot/esp32/{device_uid}/data",
    )
    mqtt_qos: int = _int("MQTT_QOS", 1)

    @property
    def mqtt_topics(self) -> list[str]:
        return [topic.strip() for topic in self.mqtt_topics_raw.split(",") if topic.strip()]

    @property
    def mysql_config(self) -> dict:
        return {
            "host": self.db_host,
            "port": self.db_port,
            "user": self.db_user,
            "password": self.db_password,
            "database": self.db_name,
            "pool_name": "sentinel_machina_pool",
            "pool_size": self.db_pool_size,
            "autocommit": False,
        }


settings = Settings()
