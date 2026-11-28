"""外部数据源（目前是 WebSocket 事件流）。"""

from .external_feed import ExternalFeedClient, parse_event, parse_one

__all__ = ["ExternalFeedClient", "parse_event", "parse_one"]
