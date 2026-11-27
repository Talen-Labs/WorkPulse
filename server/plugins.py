"""Open-core extension points (OSS defaults vs future Pro/Enterprise modules)."""
from typing import Protocol


class AuthPlugin(Protocol):
    """Controls admin user provisioning and permission checks."""
    allow_multi_admin: bool


class SingleAdminAuthPlugin:
    """OSS default: strictly single owner/boss admin account."""
    allow_multi_admin = False


class NotificationPlugin(Protocol):
    """Hook called when daily reports or team summaries are published."""

    def on_report_published(self, employee: dict, report: dict) -> None: ...
    def on_team_summary_published(self, summary: dict) -> None: ...


class NoopNotificationPlugin:
    def on_report_published(self, employee: dict, report: dict) -> None:
        return None

    def on_team_summary_published(self, summary: dict) -> None:
        return None


class PluginRegistry:
    def __init__(self):
        self.auth = SingleAdminAuthPlugin()
        self.notifications = NoopNotificationPlugin()
