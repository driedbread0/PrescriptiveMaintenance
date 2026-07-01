import json
import threading
from datetime import datetime
from typing import Any

import paho.mqtt.client as mqtt

from .database import MySqlStore
from .diagnostics import normalize_payload
from .settings import Settings


class MqttIngestService:
    def __init__(self, settings: Settings, store: MySqlStore):
        self.settings = settings
        self.store = store
        self._client: mqtt.Client | None = None
        self._lock = threading.RLock()
        self._connected = False
        self._started = False
        self._last_message_at: datetime | None = None
        self._last_error: str | None = None
        self._last_topic: str | None = None

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._client = self._build_client()
            self._client.connect_async(self.settings.mqtt_host, self.settings.mqtt_port, keepalive=60)
            self._client.loop_start()
            self._started = True

    def stop(self) -> None:
        with self._lock:
            if not self._client:
                return
            self._client.loop_stop()
            self._client.disconnect()
            self._client = None
            self._connected = False
            self._started = False

    def publish(self, topic: str, payload: dict[str, Any]) -> bool:
        client = self._client
        if not client:
            self._last_error = "MQTT client has not started"
            return False

        encoded = json.dumps(payload, separators=(",", ":"), default=str)
        result = client.publish(topic, encoded, qos=self.settings.mqtt_qos)
        try:
            result.wait_for_publish(timeout=2)
        except RuntimeError:
            pass
        ok = result.rc == mqtt.MQTT_ERR_SUCCESS
        if not ok:
            self._last_error = f"MQTT publish failed with code {result.rc}"
        return ok

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self.settings.mqtt_enabled,
                "started": self._started,
                "connected": self._connected,
                "host": self.settings.mqtt_host,
                "port": self.settings.mqtt_port,
                "topics": self.settings.mqtt_topics,
                "qos": self.settings.mqtt_qos,
                "last_topic": self._last_topic,
                "last_message_at": self._last_message_at.isoformat(sep=" ") if self._last_message_at else None,
                "last_error": self._last_error,
            }

    def _build_client(self) -> mqtt.Client:
        try:
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=self.settings.mqtt_client_id)
        except AttributeError:
            client = mqtt.Client(client_id=self.settings.mqtt_client_id)

        if self.settings.mqtt_username:
            client.username_pw_set(self.settings.mqtt_username, self.settings.mqtt_password or None)

        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        return client

    def _on_connect(self, client: mqtt.Client, _userdata: Any, _flags: Any, reason_code: Any, *_extra: Any) -> None:
        connected = self._reason_code_ok(reason_code)
        with self._lock:
            self._connected = connected
            self._last_error = None if connected else f"MQTT connect failed: {reason_code}"

        if connected:
            for topic in self.settings.mqtt_topics:
                client.subscribe(topic, qos=self.settings.mqtt_qos)

    def _on_disconnect(self, _client: mqtt.Client, _userdata: Any, reason_code: Any, *_extra: Any) -> None:
        with self._lock:
            self._connected = False
            if not self._reason_code_ok(reason_code):
                self._last_error = f"MQTT disconnected: {reason_code}"

    def _on_message(self, _client: mqtt.Client, _userdata: Any, message: mqtt.MQTTMessage) -> None:
        topic = message.topic
        try:
            payload = message.payload.decode("utf-8")
            body = json.loads(payload)
            if not isinstance(body, dict):
                raise ValueError("MQTT payload must be a JSON object")

            topic_device_uid = extract_device_uid_from_topic(topic)
            sample = normalize_payload(body, self.settings.default_device_uid, topic_device_uid=topic_device_uid)
            self.store.ingest_sample(sample)

            with self._lock:
                self._last_topic = topic
                self._last_message_at = datetime.now()
                self._last_error = None
        except Exception as exc:
            with self._lock:
                self._last_topic = topic
                self._last_error = str(exc)

    @staticmethod
    def _reason_code_ok(reason_code: Any) -> bool:
        if reason_code is None:
            return True
        value = getattr(reason_code, "value", reason_code)
        try:
            return int(value) == 0
        except (TypeError, ValueError):
            return str(reason_code).lower() in {"0", "success", "normal disconnection"}


def extract_device_uid_from_topic(topic: str) -> str | None:
    parts = topic.split("/")
    if len(parts) >= 4 and parts[0] == "iot" and parts[1] == "esp32" and parts[-1] == "data":
        candidate = parts[2].strip()
        return candidate or None
    return None
