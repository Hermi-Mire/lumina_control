"""Extensible plugin interfaces for Smart Home ecosystems and Vision Wellness assistants."""

from .smart_home import SmartHomeProvider, SmartHomeState, WebhookSmartHomeProvider
from .vision_wellness import PostureAlert, VisionWellnessProvider, VisionWellnessStub

__all__ = [
    "SmartHomeProvider",
    "SmartHomeState",
    "WebhookSmartHomeProvider",
    "PostureAlert",
    "VisionWellnessProvider",
    "VisionWellnessStub",
]
