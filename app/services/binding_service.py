"""后台查询主播申请，在 Qt 主线程交付当前选中绑定的状态。"""

from __future__ import annotations

from threading import Thread

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from ..feeds.dmj_binding import BindingError, apply_binding, refresh_binding


class BindingService(QObject):
    changed = Signal(str, str, str)  # state, room, application id
    received = Signal(str, object)  # events URL, Binding
    _finished = Signal(int, object, str, bool)

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.url = ""
        self.room = ""
        self.application_id = ""
        self.state = "idle"
        self._generation = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(5000)
        self._timer.timeout.connect(self._poll)
        self._finished.connect(self._on_result, Qt.ConnectionType.QueuedConnection)

    def cancel(self) -> None:
        self._generation += 1
        self._timer.stop()
        self.url = self.room = self.application_id = ""
        self._set_state("idle")

    def request_from_settings(self, url: str, room: str, anchor: str) -> None:
        self.request(url, room, anchor, recover_local=not anchor)

    def request(self, url: str, room: str, anchor: str = "", *, recover_local: bool = False) -> None:
        if (url, room) == (self.url, self.room) and self.state in ("submitting", "checking"):
            return
        self._generation += 1
        self._timer.stop()
        if (url, room) != (self.url, self.room):
            self.application_id = ""
        self.url, self.room = url, room
        self._set_state("submitting" if anchor else "checking")
        self._work(anchor, recover_local=recover_local)

    def _set_state(self, state: str) -> None:
        self.state = state
        self.changed.emit(state, self.room, self.application_id)

    def _poll(self) -> None:
        self._work("")

    def _work(self, anchor: str, *, recover_local: bool = False) -> None:
        generation, url, room = self._generation, self.url, self.room

        def run() -> None:
            try:
                if anchor:
                    binding = apply_binding(url, room, anchor)
                else:
                    binding = refresh_binding(url, room, recover_local=recover_local)
                result = (generation, binding, "", False)
            except BindingError as exc:
                # 丢失提交响应时不能重复 POST；只有查询允许定时重试。
                result = (generation, None, exc.code, exc.retryable and not anchor)
            except Exception:
                result = (generation, None, "error", False)
            try:
                self._finished.emit(*result)
            except RuntimeError:
                pass  # Qt 正在退出，凭据由工作线程先行保存。

        try:
            # 提交已发出时，即使关闭整个客户端也应收完这一次响应并保存领取凭据。
            Thread(target=run, name="dmj-binding", daemon=not bool(anchor)).start()
        except RuntimeError:
            self._set_state("error")

    def _on_result(self, generation: int, binding, error: str, retryable: bool) -> None:
        if generation != self._generation:
            return
        if binding is None:
            self._set_state(error)
            if retryable:
                self._timer.start()
            return
        self.application_id = binding.id
        self.received.emit(self.url, binding)
        if generation != self._generation:
            return
        if binding.status == "approved":
            state = "ready" if binding.receiver_token else "waiting"
        else:
            state = binding.status
        self._set_state(state)
        if state in ("pending", "waiting"):
            self._timer.start()
