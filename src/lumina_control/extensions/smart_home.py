"""Extensible Smart Home bridge interface (Home Assistant, Mi Home, HomeKit, HarmonyOS).

Recommended integration paths for future development or community PRs:
- Universal bridge (best for Mi Home + Apple HomeKit + Huawei): Home Assistant REST / Webhook API.
- Mi Home / Yeelight LAN: `python-miio` / Yeelight local TCP protocol (e.g., Mi Monitor Light Bar 1S).
- Apple HomeKit: local HAP via `aiohomekit` or Home Assistant HomeKit Bridge.
- Huawei Smart Life (HarmonyOS Connect): Home Assistant community integration or webhook scenes.
"""

from __future__ import annotations

import json
import logging
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Optional

from ..i18n import L

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SmartHomeState:
    """Snapshot pushed to smart-home lighting ecosystems whenever screen lighting updates."""

    avg_brightness_pct: int
    eye_care_kelvin: int
    estimated_indoor_lux: float
    adaptive_mode: str


class SmartHomeProvider(ABC):
    """Plugin interface for syncing desk lamps / room lighting with Lumina Control."""

    provider_id: str = "smart_home_generic"
    display_name: str = "智能家居联动接口"
    description: str = "同步屏幕亮度/色温至智能台灯或全屋照明"

    @abstractmethod
    def is_enabled(self) -> bool:
        """Return True when configured and active."""

    @abstractmethod
    def sync_lighting(self, state: SmartHomeState) -> bool:
        """Push updated lighting state to the smart-home ecosystem."""


class WebhookSmartHomeProvider(SmartHomeProvider):
    """Built-in lightweight HTTP Webhook bridge (compatible with Home Assistant / Mi / HomeKit bridges)."""

    provider_id = "smart_home_webhook"

    @property
    def display_name(self) -> str:
        return L(
            "智能家居 Webhook 联动（预留 / Home Assistant 兼容）",
            "Smart Home Webhook Bridge (Reserved / Home Assistant)",
        )

    @property
    def description(self) -> str:
        return L(
            "已预留 SmartHomeProvider 插件接口，可通过 Webhook 桥接 Home Assistant、"
            "米家屏幕挂灯、Apple HomeKit 与华为智慧生活场景",
            "Reserved SmartHomeProvider plugin interface for syncing with Home Assistant, "
            "Mi Home, Apple HomeKit, and Huawei Smart Life",
        )

    def __init__(self, webhook_url: str = "", timeout_sec: float = 3.0) -> None:
        self.webhook_url = webhook_url.strip()
        self.timeout_sec = timeout_sec

    def is_enabled(self) -> bool:
        return bool(self.webhook_url)

    def sync_lighting(self, state: SmartHomeState) -> bool:
        if not self.is_enabled():
            return False
        try:
            payload = json.dumps(asdict(state)).encode("utf-8")
            req = urllib.request.Request(
                self.webhook_url,
                data=payload,
                headers={"Content-Type": "application/json", "User-Agent": "LuminaControl/0.5"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                return 200 <= resp.status < 300
        except Exception as exc:
            _logger.debug("SmartHome webhook push failed: %r", exc)
            return False
