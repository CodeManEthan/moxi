"""Register services' session events with turns."""

LISTENERS = (
    (("gone", "ready"), "moxi_services.background_shell:on_session_cycle"),
)

__all__ = ["LISTENERS"]
