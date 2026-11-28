"""扫码登录对话框：手机 B 站扫码后自动写入 Cookie。

B 站二维码只有约 3 分钟有效期，过了就直接返回「二维码失效」。所以这里做了两件事：
1. 倒计时还剩一点就提前自动换一张，用户不会拿着过期的码去扫；
2. 登录成功后立刻用 Cookie 查一次账号信息，确认登录态真的生效再关闭窗口。
"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QRectF, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from ..bilibili import login
from ..i18n import tr

try:  # 二维码用纯算法库，打成 exe 时会被一起打包
    import qrcode
except Exception:  # noqa: BLE001
    qrcode = None  # type: ignore[assignment]

QR_PIXELS = 224
TICK_MS = 1000
POLL_INTERVAL = 1.5  # 秒：两次状态查询的最小间隔
QR_TTL = 175  # 秒：二维码实际有效期约 180 秒，留一点余量
AUTO_REFRESH_AT = 20  # 秒：网页码剩余不足这么多就提前换一张
TV_REFRESH_AT = 8  # 秒：TV 码拿不到「已扫」反馈，别太早换掉手机正在确认的那张


def _qr_pixmap(data: str, target: int = QR_PIXELS) -> QPixmap:
    """把二维码内容画成位图（不依赖 Pillow）。"""
    if qrcode is None or not data:
        return QPixmap()
    qr = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(data)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    count = len(matrix)
    if not count:
        return QPixmap()
    pixmap = QPixmap(target, target)
    pixmap.fill(QColor("#FFFFFF"))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, False)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#111111"))
    cell = target / count
    for row_index, row in enumerate(matrix):
        for col_index, filled in enumerate(row):
            if filled:
                painter.drawRect(
                    QRectF(col_index * cell, row_index * cell, cell + 0.5, cell + 0.5)
                )
    painter.end()
    return pixmap


class _Bridge(QObject):
    done = Signal(int, str, object, object)  # 代号, 任务类型, 结果, 异常


class _Job(QRunnable):
    def __init__(self, token: int, kind: str, func, bridge: _Bridge) -> None:
        super().__init__()
        self._token = token
        self._kind = kind
        self._func = func
        self._bridge = bridge

    def run(self) -> None:
        try:
            self._bridge.done.emit(self._token, self._kind, self._func(), None)
        except Exception as exc:  # noqa: BLE001
            self._bridge.done.emit(self._token, self._kind, None, exc)


class LoginDialog(QDialog):
    """扫码登录。成功时 self.cookie / self.uname 分别是 Cookie 和昵称。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("login.title"))
        self.setModal(True)
        self.setMinimumWidth(360)
        self.cookie = ""
        self.uname = ""

        # _token 每换一张二维码就 +1，用来丢弃上一张码迟到回来的结果
        self._token = 0
        self._key = ""
        self._kind = login.KIND_TV
        self._deadline = 0.0
        self._last_poll = 0.0
        self._scanned = False
        self._pending_cookie = ""
        self._notice = ""
        self._running: dict[tuple[int, str], _Job] = {}  # 持有引用，避免被 GC 掉

        self._bridge = _Bridge(self)
        self._bridge.done.connect(self._on_job_done)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)

        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 16)
        layout.setSpacing(8)

        top = QLabel(tr("login.why"))
        top.setWordWrap(True)
        top.setStyleSheet("color: #5A6472;")
        layout.addWidget(top)

        self._qr_label = QLabel()
        self._qr_label.setAlignment(Qt.AlignCenter)
        self._qr_label.setFixedHeight(QR_PIXELS + 4)
        layout.addWidget(self._qr_label)

        self._status = QLabel(tr("login.waiting"))
        self._status.setAlignment(Qt.AlignCenter)
        self._status.setWordWrap(True)
        self._status.setMinimumHeight(40)
        layout.addWidget(self._status)

        self._hint = QLabel("")
        self._hint.setAlignment(Qt.AlignCenter)
        self._hint.setStyleSheet("color: #8A93A0;")
        layout.addWidget(self._hint)

        buttons = QHBoxLayout()
        self._refresh_btn = QPushButton(tr("login.refresh"))
        self._refresh_btn.clicked.connect(lambda: self._restart())
        self._close_btn = QPushButton(tr("btn.cancel"))
        self._close_btn.clicked.connect(self.reject)
        buttons.addWidget(self._refresh_btn)
        buttons.addStretch(1)
        buttons.addWidget(self._close_btn)
        layout.addLayout(buttons)

        self._restart()

    # ------------------------------------------------------------------
    @property
    def logged_in(self) -> bool:
        return bool(self.cookie)

    def _waiting_text(self) -> str:
        return tr("login.waiting_tv") if self._kind == login.KIND_TV else tr("login.waiting")

    def _refresh_margin(self) -> int:
        return AUTO_REFRESH_AT if self._kind == login.KIND_WEB else TV_REFRESH_AT

    def _restart(self, reason: str = "") -> None:
        """换一张新二维码。reason 非空时当作提示语显示。"""
        self._token += 1
        self._key = ""
        self._scanned = False
        self._deadline = 0.0
        self._last_poll = 0.0
        self._pending_cookie = ""
        self.cookie = ""
        self.uname = ""
        self._timer.stop()
        self._refresh_btn.setEnabled(False)
        self._qr_label.setPixmap(QPixmap())
        self._hint.setText("")
        self._notice = reason
        if reason:
            self._status.setText(reason)
            self._status.setStyleSheet("color: #9A6A1A;")
        else:
            self._status.setText(self._waiting_text())
            self._status.setStyleSheet("")
        self._start_job("qr", login.new_qrcode)

    # ------------------------------------------------------------------
    def _tick(self) -> None:
        if not self._key:
            return
        now = time.monotonic()
        left = int(self._deadline - now)
        # 快到期就自己换一张，别让用户扫到一张马上失效的码；
        # 已经扫过的不换——手机上正在确认，换码会把这个确认作废
        if left <= self._refresh_margin() and not self._scanned:
            self._restart(tr("login.refreshed"))
            return
        self._hint.setText("" if self._scanned else tr("login.countdown", sec=left))
        if now - self._last_poll >= POLL_INTERVAL:
            self._poll()

    def _poll(self) -> None:
        if not self._key:
            return
        self._last_poll = time.monotonic()
        key = self._key
        self._start_job("poll", lambda: login.poll_qrcode(key))

    def _start_job(self, kind: str, func) -> None:
        token = (self._token, kind)
        if token in self._running:
            return
        job = _Job(self._token, kind, func, self._bridge)
        self._running[token] = job
        self._pool.start(job)

    def _on_job_done(self, token: int, kind: str, result, error) -> None:
        self._running.pop((token, kind), None)
        if token != self._token:  # 上一张二维码的迟到结果，直接丢弃
            return
        if kind == "qr":
            self._on_qr(result, error)
        elif kind == "poll":
            self._on_poll(result, error)
        elif kind == "verify":
            self._on_verify(result, error)

    # ------------------------------------------------------------------
    def _on_qr(self, result, error) -> None:
        if error is not None or not result:
            self._fail(str(error or tr("login.error")))
            return
        url, key = result
        self._key = key
        self._kind = login.qr_kind(key)
        self._deadline = time.monotonic() + QR_TTL
        pixmap = _qr_pixmap(url)
        if pixmap.isNull():
            self._fail(tr("login.no_qr_lib"))
            return
        self._qr_label.setPixmap(pixmap)
        # 刚换过码就保留「已自动换新」的提示，别让用户以为还是刚才那张
        if self._notice:
            self._status.setText(self._notice)
            self._status.setStyleSheet("color: #9A6A1A;")
        else:
            self._status.setText(self._waiting_text())
            self._status.setStyleSheet("")
        self._hint.setText(tr("login.countdown", sec=QR_TTL))
        self._refresh_btn.setEnabled(True)
        self._timer.start()

    def _on_poll(self, result, error) -> None:
        if error is not None:
            if isinstance(error, login.LoginError):
                # 接口明确报错（风控 / 参数异常）：换一张码继续
                self._restart(tr("login.error"))
            # 纯网络抖动就当没发生，下一拍继续问
            return
        status, cookie = result
        if status == login.STATUS_WAIT:
            if not self._scanned:
                self._notice = ""
                self._status.setText(self._waiting_text())
                self._status.setStyleSheet("")
        elif status == login.STATUS_SCANNED:
            if not self._scanned:
                self._scanned = True
                self._notice = ""
                self._hint.setText("")
            self._status.setText(tr("login.scanned"))
            self._status.setStyleSheet("color: #1B7F4B;")
        elif status == login.STATUS_OK:
            self._timer.stop()
            self._hint.setText("")
            self._status.setText(tr("login.verifying"))
            self._status.setStyleSheet("color: #1B7F4B;")
            self._pending_cookie = cookie
            self._start_job("verify", lambda: login.fetch_account(cookie))
        elif status == login.STATUS_EXPIRED:
            self._restart(tr("login.refreshed"))

    def _on_verify(self, result, error) -> None:
        if isinstance(error, login.LoginError):
            # Cookie 拿到了但账号接口说没登录：这张码作废，重新来
            self._restart(tr("login.verify_failed"))
            return
        # 网络异常不影响结论，Cookie 本身是好的，先存下来
        if result:
            self.uname = str(result.get("uname") or "")
        self.cookie = self._pending_cookie
        self._timer.stop()
        self._hint.setText("")
        self._status.setText(
            tr("login.success_as", name=self.uname) if self.uname else tr("login.success")
        )
        self._status.setStyleSheet("color: #1B7F4B; font-weight: 600;")
        QTimer.singleShot(500, self.accept)

    def _fail(self, message: str) -> None:
        self._timer.stop()
        self._status.setText(message)
        self._status.setStyleSheet("color: #B03A3A;")
        self._refresh_btn.setEnabled(True)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().closeEvent(event)
