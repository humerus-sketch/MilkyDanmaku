"""弹幕列表视图：自下而上堆叠 + 滚动动画（纯绘制，无子控件）。"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from itertools import chain

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QTimer, QVariantAnimation, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QWidget

from ..config import AppConfig
from ..models import KIND_DANMAKU, KIND_SUPER_CHAT, DanmakuMessage
from .avatar import AvatarLoader
from .badge import draw_guard_fx
from .renderer import (
    GIFT_ICON_KEY, NATIVE_EMOTE_KEY, VisualItem, draw_paid_effect, paid_effect_bounds,
    paid_effect_duration, render_item,
)

# 大航海牌与付费条目动效共用刷新节拍（≈30fps）。
FX_FRAME_MS = 33

# 新弹幕淡入：不是「啪」地整条出现，而是在 0.45 秒里由淡转实，
# 配合滚动缓动一起用，观感柔和很多
FADE_IN_SECONDS = 0.45
FADE_IN_MIN_ALPHA = 0.25
# 淡入的 alpha 是 paintEvent 里逐帧现算的，必须有持续重绘才能从 0.25 爬到 1.0。
# 滚动动画 / 舰长特效都不保证在跑（关了动画、动画提前结束、普通弹幕没特效），
# 所以要一个专门的短定时器兜底重绘，否则最新一条会永远卡在半透明的暗色上。
FADE_FRAME_MS = 40

# 每帧共享渲染预算。有付费互动在排队时先处理实时消息。
DRAIN_INTERVAL_MS = 16
BATCH_PER_FRAME = 5
MAX_PENDING = 60
MAX_PENDING_INTERACTIONS = 32
MAX_PENDING_BACKFILL = 60
MAX_RETAINED_LIVE = 60
MAX_RETAINED_INTERACTIONS = 12
MAX_RETAINED_BACKFILL = 24
MAX_REPAINT_ON_ASSET = 4
MAX_TIMER_INTERVAL_MS = 2_147_483_647
MIN_LAYOUT_WIDTH = 120.0


def _sc_expired(msg: DanmakuMessage, now: float) -> bool:
    return msg.sc_deadline is not None and msg.sc_deadline <= now


def _chat_key(msg: DanmakuMessage) -> tuple[str, int] | None:
    if msg.kind == KIND_DANMAKU and msg.sequence > 0:
        return msg.instance_id, msg.sequence
    return None


class DanmakuView(QWidget):
    """渲染弹幕列表。新弹幕自底部进入，旧弹幕向上滚动并逐渐淡出。"""

    def __init__(
        self,
        cfg: AppConfig,
        avatar_loader: AvatarLoader,
        emote_loader: AvatarLoader | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self._cfg = cfg
        self._loader = avatar_loader
        self._emotes = emote_loader
        self._items: list[VisualItem] = []
        self._by_id: dict[str, VisualItem] = {}
        self._pending: list[DanmakuMessage] = []
        self._pending_backfill: dict[tuple[str, int], DanmakuMessage] = {}
        self._backfilled_ids: set[str] = set()
        self._asset_refresh_ids: set[str] = set()
        self._dropped = 0
        self._shift = 0.0
        self._top_inset = 0
        self._solid_bg: QColor | None = None
        # 预览缩放：只影响绘制与离屏渲染的清晰度，逻辑尺寸（换行宽度）保持不变。
        # 悬浮窗本体永远是 1.0。
        self._zoom = 1.0
        self._layout_width: int | None = None
        # 滚轮回翻的位移（逻辑像素，0 = 跟着最新一条）。上限由「保留条数」决定，
        # 老弹幕被 _trim 丢掉之后自然也翻不到了。
        self._scroll = 0.0
        # 画面改变时递增，推流窗仅在需要时重绘，主窗隐藏也能继续更新。
        self._paint_seq = 0
        self._main_visible = False
        self._stream_visible = False
        self._anim = QVariantAnimation(self)
        # 缓出：起身快、落位慢，避免线性匀速那种「硬拽」的感觉
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self._anim.finished.connect(self._on_anim_finished)

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(70)
        self._resize_timer.timeout.connect(self._rerender_all)

        # 高频弹幕削峰：定时器在同一帧里合并一批消息，只重绘一次
        self._drain_timer = QTimer(self)
        self._drain_timer.setInterval(DRAIN_INTERVAL_MS)
        self._drain_timer.timeout.connect(self._drain_pending)

        # 两窗的待绘制与在屏 SC 共用一个到期时钟。
        self._sc_expiry_timer = QTimer(self)
        self._sc_expiry_timer.setSingleShot(True)
        self._sc_expiry_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._sc_expiry_timer.timeout.connect(self._expire_super_chats)
        self._sc_repaint_at = 0.0

        # 新弹幕淡入时钟：只要有条目还在 0.45s 淡入期内就跑，走完自动停
        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(FADE_FRAME_MS)
        self._fade_timer.timeout.connect(self._tick_fade)

        # 大航海牌与付费条目动效共用时钟。
        self._fx_phase = 0.0
        self._fx_timer = QTimer(self)
        self._fx_timer.setInterval(FX_FRAME_MS)
        self._fx_timer.timeout.connect(self._tick_fx)

        self._loader.loaded.connect(self._on_avatar_loaded)
        if self._emotes is not None:
            self._emotes.loaded.connect(self._on_emote_loaded)

    # ------------------------------------------------------------------
    def set_config(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self._rerender_all()

    def set_zoom(self, zoom: float, *, layout_width: int | None = None) -> None:
        """设置预览缩放。指定逻辑宽度时，换行与左右对齐都以该宽度为准。"""
        zoom = float(zoom)
        if layout_width is None:
            zoom = max(0.5, min(4.0, zoom))
            zoom_unchanged = abs(zoom - self._zoom) < 1e-3
        else:
            zoom = min(4.0, zoom) if math.isfinite(zoom) and zoom > 0 else 1.0
            zoom_unchanged = zoom == self._zoom
        if layout_width == self._layout_width and zoom_unchanged:
            return
        self._zoom = zoom
        self._layout_width = layout_width
        self._rerender_all()

    @property
    def zoom(self) -> float:
        return self._zoom

    def translation_entries(self, target: str = "main") -> list[tuple]:
        """指定窗口当前视野内的译文行：[(TransLayout, x, y, alpha)]。

        坐标是控件本地像素，算法与 paint_content 一致。现在窗口都直接画整张
        位图，这个接口留给检查脚本 / 需要单独标注译文的场景。
        """
        if not self._items:
            return []
        ap = self._cfg.appearance
        zoom = self._zoom
        view_width = self._logical_width()
        view_height = self.height() / zoom
        horizontal_margin = self._horizontal_margin(view_width)
        inset = float(self._top_inset)
        cursor = view_height - float(ap.content_margin) + (0.0 if target == "stream" else self._scroll)
        fade = min(90.0, max(26.0, view_height * 0.16))
        right_align = ap.align_right
        split = self._split_trans()
        now = time.monotonic()
        entries: list[tuple] = []
        for item in reversed(self._items):
            if _sc_expired(item.msg, now):
                continue
            _, item_w, item_h, _ = item.variant(target, split)
            top = cursor - item_h + self._shift
            if top < view_height + 40 and top + item_h > inset - 40:
                alpha = 1.0
                if ap.fade_top and top < inset:
                    ratio = max(0.0, min(1.0, (top - inset + fade) / fade))
                    alpha = ratio * ratio * (3.0 - 2.0 * ratio)
                age = now - item.born
                if age < FADE_IN_SECONDS and not item.msg.is_special():
                    ratio = max(0.0, age / FADE_IN_SECONDS)
                    ease = ratio * ratio * (3.0 - 2.0 * ratio)
                    alpha *= FADE_IN_MIN_ALPHA + (1.0 - FADE_IN_MIN_ALPHA) * ease
                layout = item.translation_layout(target, split)
                if alpha > 0.01 and layout is not None:
                    x = view_width - horizontal_margin - item_w if right_align else horizontal_margin
                    entries.append((layout, x * zoom, top * zoom, alpha))
            cursor -= item_h + ap.item_spacing
            if cursor < -200:
                break
        return entries

    def set_solid_background(self, color: QColor | None) -> None:
        """OBS 采集模式下铺一层不透明底色；None 表示恢复透明。"""
        self._solid_bg = QColor(color) if color is not None else None
        if self._solid_bg is None:
            self.setAutoFillBackground(False)
            self.setAttribute(Qt.WA_NoSystemBackground, True)
        else:
            self.setAttribute(Qt.WA_NoSystemBackground, False)
            palette = self.palette()
            palette.setColor(QPalette.Window, self._solid_bg)
            self.setPalette(palette)
            self.setAutoFillBackground(True)
        self._request_repaint()

    def set_top_inset(self, value: int) -> None:
        """编辑模式下为顶部状态条预留空间，避免遮挡弹幕。"""
        value = max(0, int(value))
        if value != self._top_inset:
            self._top_inset = value
            self._request_repaint()

    @property
    def top_inset(self) -> int:
        """顶部被状态条裁掉的高度（绘制与滚动范围都要避让）。"""
        return int(self._top_inset)

    def clear(self) -> None:
        self._items.clear()
        self._by_id.clear()
        self._pending.clear()
        self._backfilled_ids.clear()
        self._asset_refresh_ids.clear()
        self._pending_backfill.clear()
        self._drain_timer.stop()
        self._sc_expiry_timer.stop()
        self._sc_repaint_at = 0.0
        self._anim.stop()
        self._fade_timer.stop()
        self._shift = 0.0
        self._scroll = 0.0
        self._sync_fx()
        self._request_repaint()

    def remove_super_chats(self, instance_id: str, sc_ids: set[str]) -> None:
        """从待绘制队列和双窗共用的列表撤回指定 SC。"""
        def recalled(msg: DanmakuMessage) -> bool:
            return (
                msg.kind == KIND_SUPER_CHAT
                and msg.instance_id == instance_id
                and msg.sc_id in sc_ids
            )

        self._remove_sc_items(recalled)
        self._sync_sc_expiry()

    def _expire_super_chats(self) -> None:
        now = time.monotonic()
        self._remove_sc_items(lambda msg: _sc_expired(msg, now))
        if self._sc_repaint_at and self._sc_repaint_at <= now:
            self._sc_repaint_at = 0.0
            self._request_repaint()
        self._sync_sc_expiry()

    def _sync_sc_expiry(self) -> None:
        messages = chain(self._pending, (item.msg for item in self._items))
        deadline = min(
            (msg.sc_deadline for msg in messages if msg.sc_deadline is not None),
            default=None,
        )
        if deadline is None:
            self._sc_expiry_timer.stop()
            self._sc_repaint_at = 0.0
            return
        now = time.monotonic()
        if self._is_displayed() and any(item.sc_countdown is not None for item in self._items):
            if not self._sc_repaint_at:
                self._sc_repaint_at = now + 1.0
            deadline = min(deadline, self._sc_repaint_at)
        else:
            self._sc_repaint_at = 0.0
        delay_ms = min(MAX_TIMER_INTERVAL_MS, (deadline - now) * 1000)
        self._sc_expiry_timer.start(max(1, math.ceil(delay_ms)))

    def _remove_sc_items(self, should_remove: Callable[[DanmakuMessage], bool]) -> None:
        self._pending = [msg for msg in self._pending if not should_remove(msg)]
        if not self._pending and not (self._pending_backfill or self._asset_refresh_ids):
            self._drain_timer.stop()

        kept = [item for item in self._items if not should_remove(item.msg)]
        if len(kept) == len(self._items):
            return
        anchor = self._scroll_anchor()
        self._items = kept
        self._by_id = {item.msg.msg_id: item for item in kept}
        self._asset_refresh_ids.intersection_update(self._by_id)
        self._anim.stop()
        self._shift = 0.0
        self._restore_scroll_anchor(anchor)
        self._sync_fade()
        self._sync_fx()
        self._request_repaint()

    @property
    def pending_count(self) -> int:
        """积压未渲染的条数（调试 / 状态提示用）。"""
        return len(self._pending) + len(self._pending_backfill)

    @property
    def dropped_count(self) -> int:
        return self._dropped

    @property
    def count(self) -> int:
        return len(self._items)

    @property
    def content_height(self) -> float:
        """主播窗内容的总高度（含上下留白，逻辑像素）。"""
        return self.content_height_for("main")

    def content_height_for(self, target: str) -> float:
        """按目标窗口实际显示的译文版式计算内容高度。"""
        if not self._items:
            return 0.0
        ap = self._cfg.appearance
        split = self._split_trans()
        total = sum(item.variant(target, split)[2] for item in self._items)
        total += float(ap.item_spacing) * (len(self._items) - 1)
        return total + float(ap.content_margin) * 2

    @property
    def history_scroll(self) -> float:
        """当前回翻位移（0 = 停在最新一条）。"""
        return self._scroll

    def _max_scroll(self) -> float:
        """最多能往回翻多少：翻到最旧一条的顶部为止。"""
        if not self._items:
            return 0.0
        spacing = float(self._cfg.appearance.item_spacing)
        total = sum(self._main_height(item) for item in self._items)
        total += spacing * max(0, len(self._items) - 1)
        total += float(self._cfg.appearance.content_margin) + float(self._top_inset)
        return max(0.0, total - self.height() / self._zoom)

    def scroll_history(self, steps: float) -> bool:
        """滚轮回翻历史：steps > 0 表示往回（看更早的）。

        返回是否真的移动了——没动的话调用方可以把手势让给别人（比如 Ctrl+滚轮调字号）。
        """
        if not self._cfg.appearance.wheel_history:
            return False
        step_px = max(36.0, float(self._cfg.appearance.font_size) * 2.0)
        target = max(0.0, min(self._max_scroll(), self._scroll + steps * step_px))
        if abs(target - self._scroll) < 0.5:
            return False
        self._scroll = target
        self._request_repaint()
        return True

    # ------------------------------------------------------------------
    def add_message(self, msg: DanmakuMessage) -> None:
        """按到达顺序入队，普通消息与付费互动分别限量。"""
        if msg.sc_deadline is not None and _sc_expired(msg, time.monotonic()):
            return
        key = _chat_key(msg)
        if key is not None:
            self._pending_backfill.pop(key, None)
        if self._find_pending(msg.msg_id) is not None:
            return

        interaction = msg.is_special()
        limit = MAX_PENDING_INTERACTIONS if interaction else MAX_PENDING
        same_kind = [
            index for index, queued in enumerate(self._pending)
            if queued.is_special() == interaction
        ]
        if len(same_kind) >= limit:
            self._pending.pop(same_kind[0])
            self._dropped += 1
        self._pending.append(msg)
        if msg.sc_deadline is not None:
            self._sync_sc_expiry()
        if not self._drain_timer.isActive():
            self._drain_timer.start()

    def backfill_chat(self, messages: tuple[DanmakuMessage, ...]) -> bool:
        """排队补回同场普通弹幕，返回是否超过本地显示上限。"""
        if not messages:
            return False
        known_ids, known_keys = self._known_messages()
        known_ids.update(msg.msg_id for msg in self._pending_backfill.values())
        added = False
        for msg in messages:
            key = _chat_key(msg)
            if key is None or key in known_keys or key in self._pending_backfill:
                continue
            if msg.msg_id in known_ids:
                continue
            self._pending_backfill[key] = msg
            known_ids.add(msg.msg_id)
            added = True
        truncated = added and len(self._pending_backfill) > self._backfill_limit()
        if len(self._pending_backfill) > MAX_PENDING_BACKFILL:
            keys = sorted(self._pending_backfill, key=lambda key: key[1])
            self._pending_backfill = {
                key: self._pending_backfill[key] for key in keys[-MAX_PENDING_BACKFILL:]
            }
        if self._pending_backfill and self._is_displayed() and not self._drain_timer.isActive():
            self._drain_timer.start()
        return truncated

    def _known_messages(self) -> tuple[set[str], set[tuple[str, int] | None]]:
        messages = self._pending + [item.msg for item in self._items]
        return {msg.msg_id for msg in messages}, {_chat_key(msg) for msg in messages}

    def _drain_pending(self) -> None:
        live_budget = BATCH_PER_FRAME
        displayed = self._is_displayed()
        can_render_backfill = displayed and bool(self._pending_backfill)
        can_refresh_assets = displayed and bool(self._asset_refresh_ids)
        if not any(msg.is_special() for msg in self._pending):
            live_budget -= int(can_render_backfill) + int(can_refresh_assets)
        batch = self._pending[:live_budget]
        self._pending = self._pending[live_budget:]
        anchor = self._scroll_anchor()
        start_shift = self._shift
        first_height = 0.0
        changed = False
        for msg in batch:
            item, appended = self._insert_live(msg)
            if item is not None:
                changed = True
                if appended and not first_height:
                    first_height = self._main_height(item)
        remaining = BATCH_PER_FRAME - len(batch)
        if can_refresh_assets and remaining:
            asset_budget = 1 if can_render_backfill else remaining
            refreshed, assets_changed = self._refresh_assets(asset_budget)
            remaining -= refreshed
            changed = assets_changed or changed
        if can_render_backfill:
            changed = self._drain_backfill(remaining) or changed
        has_background_work = self._pending_backfill or self._asset_refresh_ids
        if not self._pending and not (displayed and has_background_work):
            self._drain_timer.stop()
        if not changed:
            return

        self._trim()
        if any(msg.sc_deadline is not None for msg in batch):
            self._sync_sc_expiry()
        self._restore_scroll_anchor(anchor)
        if (
            first_height
            and self._cfg.appearance.animate
            and self._is_displayed()
            and self.width() > 20
        ):
            start = start_shift - first_height
            max_lag = first_height * 2.5 + 40
            if start < -max_lag:
                start = -first_height
            # 一帧只为新到达的实时弹幕启动一次滚动。
            self._anim.stop()
            self._anim.setStartValue(float(start))
            self._anim.setEndValue(0.0)
            self._anim.setDuration(self._duration(abs(start)))
            self._anim.start()
        self._sync_fade()
        self._sync_fx()
        self._request_repaint()

    def _insert_live(self, msg: DanmakuMessage) -> tuple[VisualItem | None, bool]:
        if msg.sc_deadline is not None and _sc_expired(msg, time.monotonic()):
            return None, False
        old = self._by_id.get(msg.msg_id)
        key = _chat_key(msg)
        if old is None and key is not None:
            old = next((item for item in self._items if _chat_key(item.msg) == key), None)
        if old is not None and old.msg.msg_id not in self._backfilled_ids:
            return None, False
        item = self._render(msg)
        if item is None:
            return None, False
        if old is None:
            return item, self._insert_ordered(item)

        # 同一序号先由历史补回时，用实时版本原地更新，保留它已经完成的淡入。
        index = self._index_of(old)
        if index < 0:
            return None, False
        self._items[index] = self._keep_born(old, item)
        self._by_id.pop(old.msg.msg_id, None)
        self._backfilled_ids.discard(old.msg.msg_id)
        self._by_id[msg.msg_id] = item
        return item, False

    def _drain_backfill(self, budget: int) -> bool:
        if budget <= 0 or not self._pending_backfill:
            return False
        if len(self._backfilled_ids) >= self._backfill_limit():
            oldest = next(item.msg for item in self._items if item.msg.msg_id in self._backfilled_ids)
            # 已占满的补回区只会留下较新序号；更旧的消息无需离屏渲染。
            self._pending_backfill = {
                key: msg for key, msg in self._pending_backfill.items()
                if key[0] != oldest.instance_id or key[1] > oldest.sequence
            }
        known_ids, known_keys = self._known_messages()
        keys = sorted(self._pending_backfill, key=lambda key: key[1], reverse=True)[:budget]
        changed = False
        for key in keys:
            msg = self._pending_backfill.pop(key)
            if key in known_keys or msg.msg_id in known_ids:
                continue
            item = self._render(msg)
            if item is None:
                continue
            item.born = time.monotonic() - FADE_IN_SECONDS
            self._insert_ordered(item)
            self._backfilled_ids.add(msg.msg_id)
            known_ids.add(msg.msg_id)
            known_keys.add(key)
            changed = True
        return changed

    def _insert_ordered(self, item: VisualItem) -> bool:
        """按场次内序号插入普通弹幕，互动项保留彼此的到达顺序。"""
        self._by_id[item.msg.msg_id] = item
        key = _chat_key(item.msg)
        if key is not None:
            scene, sequence = key
            for index, queued in enumerate(self._items):
                other = _chat_key(queued.msg)
                if other is not None and other[0] == scene and other[1] > sequence:
                    self._items.insert(index, item)
                    return False
        self._items.append(item)
        return True

    def _scroll_anchor(self) -> tuple[str, float] | None:
        if self._scroll <= 0:
            return None
        remaining = self._scroll
        spacing = float(self._cfg.appearance.item_spacing)
        for item in reversed(self._items):
            height = self._main_height(item) + spacing
            if remaining < height:
                return item.msg.msg_id, remaining
            remaining -= height
        return None

    def _restore_scroll_anchor(self, anchor: tuple[str, float] | None) -> None:
        if anchor is not None:
            msg_id, offset = anchor
            spacing = float(self._cfg.appearance.item_spacing)
            for item in reversed(self._items):
                if item.msg.msg_id == msg_id:
                    self._scroll = offset
                    break
                offset += self._main_height(item) + spacing
        if self._scroll > 0:
            self._scroll = min(self._scroll, self._max_scroll())


    def _find_pending(self, msg_id: str) -> DanmakuMessage | None:
        for msg in self._pending:
            if msg.msg_id == msg_id:
                return msg
        return None

    def update_translation(
        self, msg_id: str, text: str, failed: bool = False, lang: str = ""
    ) -> None:
        item = self._by_id.get(msg_id)
        if item is None:
            # 译文可能比渲染更快回来：直接改队列里的对象，渲染时会带上最新译文
            pending = self._find_pending(msg_id)
            if pending is None:
                return
            if failed:
                pending.translate_state = 3
            else:
                pending.translated = text
                pending.translate_state = 2
                if lang:
                    pending.trans_lang = lang
            return
        msg = item.msg
        if failed:
            msg.translate_state = 3
        else:
            msg.translated = text
            msg.translate_state = 2
            # 译文语言决定它进哪个窗口（中文 → 只进推流窗，日文 → 只进主窗）
            if lang:
                msg.trans_lang = lang
        new_item = self._render(msg)
        if new_item is None:
            return
        index = self._index_of(item)
        if index >= 0:
            self._items[index] = self._keep_born(item, new_item)
        self._by_id[msg_id] = new_item
        self._request_repaint()

    def mark_translating(self, msg_id: str) -> None:
        pending = self._find_pending(msg_id)
        if pending is not None and pending.translate_state == 0:
            pending.translate_state = 1
            return
        item = self._by_id.get(msg_id)
        if item is None or item.msg.translate_state != 0:
            return
        item.msg.translate_state = 1
        new_item = self._render(item.msg)
        if new_item is None:
            return
        index = self._index_of(item)
        if index >= 0:
            self._items[index] = self._keep_born(item, new_item)
        self._by_id[msg_id] = new_item
        self._request_repaint()

    def skip_translation(self, msg_id: str) -> None:
        item = self._by_id.get(msg_id)
        if item is None or item.msg.translate_state != 1:
            return
        item.msg.translate_state = 0
        new_item = self._render(item.msg)
        if new_item is None:
            return
        index = self._index_of(item)
        if index >= 0:
            self._items[index] = self._keep_born(item, new_item)
        self._by_id[msg_id] = new_item
        self._request_repaint()

    # ------------------------------------------------------------------
    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._resize_timer.start()

    def _request_repaint(self) -> None:
        self._paint_seq += 1
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        if self._solid_bg is not None:
            # 没有弹幕时也必须铺满底色，否则 OBS 里会看到上一帧残留
            painter.fillRect(self.rect(), self._solid_bg)
        self.paint_content(painter)
        painter.end()

    def paint_content(self, painter: QPainter, target: str = "main") -> None:
        """把当前画面（气泡、原文、译文、动效）画到 painter 上。

        target 决定「这批译文该不该出现」：
          "main"   本地主窗：只画日语译文（中文弹幕的中译日）
          "stream" 推流窗口：只画中文译文（日语弹幕的日译中）
        两个窗口按各自的译文版式排版，缺少对应译文时取仅原文版。
        关掉「译文分窗」时两边使用同一份主译文。

        坐标以本控件为准，所以调用方的画布尺寸必须和控件一致。
        这里不负责 end()，也不铺底色。
        """
        if not self._items:
            return
        ap = self._cfg.appearance
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        split = self._split_trans()

        # 在逻辑坐标中绘制，预览可固定宽度以匹配推流窗。
        zoom = self._zoom
        if zoom != 1.0:
            painter.scale(zoom, zoom)
        view_width = self._logical_width()
        view_height = self.height() / zoom

        horizontal_margin = self._horizontal_margin(view_width)
        inset = float(self._top_inset)
        # 回翻时整摞内容往下推，最旧的那条就从上方进入视野
        cursor = view_height - float(ap.content_margin) + (0.0 if target == "stream" else self._scroll)
        # 顶部淡出区略放宽，弹幕是「慢慢化开」而不是走到边上被切掉
        fade = min(90.0, max(26.0, view_height * 0.16))
        right_align = ap.align_right
        now = time.monotonic()
        phase = self._fx_phase
        visible_rect = QRectF(0.0, inset, view_width, max(0.0, view_height - inset))
        paid_effects: dict[str, tuple[VisualItem, QRectF, float, float, float | None]] = {}
        if inset:
            painter.setClipRect(visible_rect, Qt.IntersectClip)

        for item in reversed(self._items):
            if _sc_expired(item.msg, now):
                continue
            pixmap, item_w, item_h, fx_rect = item.variant(target, split)
            top = cursor - item_h + self._shift
            if top < view_height + 40 and top + item_h > inset - 40:
                alpha = 1.0
                if ap.fade_top and top < inset:
                    ratio = max(0.0, min(1.0, (top - inset + fade) / fade))
                    alpha = ratio * ratio * (3.0 - 2.0 * ratio)  # smoothstep：两端都平缓
                age = now - item.born
                if age < FADE_IN_SECONDS and not item.msg.is_special():
                    ratio = max(0.0, age / FADE_IN_SECONDS)
                    ease = ratio * ratio * (3.0 - 2.0 * ratio)
                    alpha *= FADE_IN_MIN_ALPHA + (1.0 - FADE_IN_MIN_ALPHA) * ease
                if alpha > 0.01:
                    painter.setOpacity(alpha)
                    x = view_width - horizontal_margin - item_w if right_align else horizontal_margin
                    painter.drawPixmap(QPointF(x, top), pixmap)
                    if item.sc_countdown is not None:
                        item.sc_countdown.draw(painter, x, top, item_w, now)
                    if ap.paid_entry_effect and item.msg.is_special():
                        duration = paid_effect_duration(item.msg)
                        if 0.0 <= age < duration:
                            lane = paid_effect_bounds(QRectF(x, top, item_w, item_h))
                            if visible_rect.intersects(lane):
                                gift_origin = x + item.gift_fx_x if item.gift_fx_x is not None else None
                                # 从新到旧遍历，每类只保留最早仍在画面内的动效。
                                paid_effects[item.msg.kind] = (
                                    item, lane, age / duration, alpha, gift_origin,
                                )
                    if ap.guard_effect and fx_rect is not None:
                        draw_guard_fx(
                            painter, fx_rect.translated(x, top), item.msg.guard_level, phase, age
                        )
            cursor -= item_h + ap.item_spacing
            if cursor < -200:
                break

        if paid_effects:
            painter.save()
            try:
                painter.setClipRect(visible_rect, Qt.IntersectClip)
                for item, lane, progress, alpha, gift_origin in paid_effects.values():
                    painter.setOpacity(alpha)
                    draw_paid_effect(
                        painter, lane, item.msg, self._cfg, progress, gift_origin=gift_origin,
                    )
            finally:
                painter.restore()

    @property
    def paint_seq(self) -> int:
        """画面变更序号，供推流窗口判断是否需要重绘。"""
        return self._paint_seq

    def _split_trans(self) -> bool:
        """是否分别在主播窗显示日文、在推流窗显示中文。"""
        return bool(getattr(self._cfg.translation, "split_windows", True))

    def _main_height(self, item: VisualItem) -> float:
        """这条弹幕在本地主窗里占的高度（可能是「不含译文」的紧凑版）。"""
        return item.variant("main", self._split_trans())[2]

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._main_visible = True
        self._sync_window_visibility()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._main_visible = False
        self._sync_window_visibility()

    def set_stream_visible(self, visible: bool) -> None:
        self._stream_visible = visible
        self._sync_window_visibility()

    def _is_displayed(self) -> bool:
        return self._main_visible or self._stream_visible

    def _sync_window_visibility(self) -> None:
        self._sync_fade()
        self._sync_fx()
        self._sync_sc_expiry()
        if self._is_displayed():
            has_work = self._pending or self._pending_backfill or self._asset_refresh_ids
            if has_work and not self._drain_timer.isActive():
                self._drain_timer.start()
        else:
            self._drain_timer.stop()
            self._anim.stop()
            self._shift = 0.0
            self._pending = [msg for msg in self._pending if msg.is_special()]
            # 回补队列有独立上限，隐藏时留到窗口恢复后再绘制。


    # ------------------------------------------------------------------
    # 内部
    def _logical_width(self) -> float:
        if self._layout_width is not None:
            return float(self._layout_width)
        return self.width() / self._zoom

    def _horizontal_margin(self, view_width: float) -> float:
        # 窄窗保留条目的最小排版宽度，绘制和测量使用同一个水平边距。
        margin_limit = max(0.0, (view_width - MIN_LAYOUT_WIDTH) / 2.0)
        return min(max(0.0, float(self._cfg.appearance.content_margin)), margin_limit)

    def _render(self, msg: DanmakuMessage) -> VisualItem | None:
        view_width = self._logical_width()
        width = max(MIN_LAYOUT_WIDTH, view_width - self._horizontal_margin(view_width) * 2.0)
        avatar = self._loader.get(msg.face) if msg.face and self._cfg.appearance.show_avatar else None
        # 缩放时把 dpr 一起乘上去：放大后的位图仍是 1:1 物理像素，不会糊
        # （上限 5，免得 3 倍缩放 + 高分屏时离屏位图吃到几十 MB）
        dpr = min(5.0, (self.devicePixelRatioF() or 1.0) * self._zoom)
        try:
            return render_item(
                msg,
                self._cfg,
                width,
                avatar,
                dpr,
                self._emote_pixmaps(msg),
            )
        except Exception:  # noqa: BLE001
            return None

    def _emote_pixmaps(self, msg: DanmakuMessage) -> dict[str, QPixmap]:
        """取出缓存中的礼物图和表情图，缺图时先显示文字。"""
        if self._emotes is None:
            return {}
        pixmaps: dict[str, QPixmap] = {}
        if msg.gift_icon_url:
            pixmap = self._emotes.get(msg.gift_icon_url)
            if pixmap is not None and not pixmap.isNull():
                pixmaps[GIFT_ICON_KEY] = pixmap
        if not self._cfg.appearance.show_emotes:
            return pixmaps
        for key, emote in msg.emotes.items():
            pixmap = self._emotes.get(emote.url)
            if pixmap is not None and not pixmap.isNull():
                pixmaps[key] = pixmap
        if msg.emoji_img_url:
            pixmap = self._emotes.get(msg.emoji_img_url)
            if pixmap is not None and not pixmap.isNull():
                pixmaps[NATIVE_EMOTE_KEY] = pixmap
        return pixmaps

    def _duration(self, distance: float) -> int:
        speed = max(40, int(self._cfg.appearance.scroll_speed))
        # 比理论时长略长一点，给缓出留出收尾时间；上限也放宽，
        # 避免长距离时被截断成硬邦邦的急停
        return int(max(180, min(1800, distance / speed * 1150)))

    def _on_anim(self, value) -> None:
        self._shift = float(value)
        self._request_repaint()

    def _on_anim_finished(self) -> None:
        self._shift = 0.0
        self._request_repaint()

    def _index_of(self, item: VisualItem) -> int:
        for index, existing in enumerate(self._items):
            if existing is item:
                return index
        return -1

    @staticmethod
    def _keep_born(old: VisualItem, new: VisualItem) -> VisualItem:
        """重新渲染的条目沿用原来的出生时间，避免特效重复播放。"""
        new.born = old.born
        return new

    # ------------------------------------------------------------------
    # 新弹幕淡入
    def _sync_fade(self) -> None:
        """有条目还在淡入期且窗口可见时启动时钟，驱动 alpha 逐帧爬满。"""
        now = time.monotonic()
        want = self._is_displayed() and any(
            not item.msg.is_special() and now - item.born < FADE_IN_SECONDS
            for item in self._items
        )
        if want and not self._fade_timer.isActive():
            self._fade_timer.start()
        elif not want and self._fade_timer.isActive():
            self._fade_timer.stop()

    def _tick_fade(self) -> None:
        now = time.monotonic()
        if not any(
            not item.msg.is_special() and now - item.born < FADE_IN_SECONDS
            for item in self._items
        ):
            # 淡入刚走完，补一帧让最后一条以满 alpha(1.0) 定格，再停表
            self._request_repaint()
            self._fade_timer.stop()
            return
        # 滚动动画自己每帧重绘，不重复触发；动画结束 / 未开启时靠这里把
        # 最后一段 alpha 推到 1.0——这正是「最新一条偏暗」的根因所在
        if self._anim.state() == QVariantAnimation.Running:
            return
        self._request_repaint()

    # ------------------------------------------------------------------
    # 大航海牌与付费条目动效
    def _sync_fx(self) -> bool:
        """窗口可见且仍有动画需要绘制时运行定时器。"""
        ap = self._cfg.appearance
        now = time.monotonic()
        want = self._is_displayed() and any(
            (ap.guard_effect and item.fx_rect is not None)
            or (ap.paid_entry_effect and now - item.born < paid_effect_duration(item.msg))
            for item in self._items
        )
        if want and not self._fx_timer.isActive():
            self._fx_timer.start()
        elif not want and self._fx_timer.isActive():
            self._fx_timer.stop()
        return want

    def _tick_fx(self) -> None:
        if not self._sync_fx():
            self._request_repaint()
            return
        self._fx_phase += FX_FRAME_MS / 1000.0
        if self._fx_phase > 3600.0:  # 防止长时间运行后精度变差
            self._fx_phase -= 3600.0
        # 滚动动画本身每帧都会重绘，这里不再重复触发
        if self._anim.state() == QVariantAnimation.Running:
            return
        self._request_repaint()

    def _backfill_limit(self) -> int:
        return max(1, min(MAX_RETAINED_BACKFILL, int(self._cfg.appearance.max_items)))

    def _trim(self) -> None:
        ap = self._cfg.appearance
        live_limit = max(1, min(MAX_RETAINED_LIVE, int(ap.max_items)))
        interaction_limit = min(live_limit, MAX_RETAINED_INTERACTIONS)
        backfill_limit = self._backfill_limit()
        live_count = interaction_count = backfill_count = 0
        live_height = 0.0
        viewport_limit = max(0.0, self.height() / self._zoom - self._top_inset) + 400.0
        split = self._split_trans()
        kept: list[VisualItem] = []
        for item in reversed(self._items):
            if item.msg.is_special():
                if interaction_count >= interaction_limit:
                    continue
                interaction_count += 1
            elif item.msg.msg_id in self._backfilled_ids:
                if backfill_count < backfill_limit:
                    kept.append(item)
                    backfill_count += 1
                continue
            else:
                if live_count >= live_limit or (not ap.wheel_history and live_height >= viewport_limit):
                    continue
                live_count += 1

            kept.append(item)
            if not ap.wheel_history:
                height = item.variant("main", split)[2]
                if ap.stream_window:
                    height = min(height, item.variant("stream", split)[2])
                live_height += height + ap.item_spacing

        self._items = list(reversed(kept))
        self._by_id = {item.msg.msg_id: item for item in kept}
        self._backfilled_ids.intersection_update(self._by_id)
        self._asset_refresh_ids.intersection_update(self._by_id)


    def retranslate(self) -> None:
        """界面语言切换后重渲染在屏条目（「正在翻译…」这类占位文案要跟着变）。"""
        self._rerender_all()

    def _rerender_all(self) -> None:
        if not self._items:
            return
        rebuilt: list[VisualItem] = []
        for item in self._items:
            new_item = self._render(item.msg)
            if new_item is not None:
                rebuilt.append(self._keep_born(item, new_item))
        self._items = rebuilt
        self._trim()
        self._scroll = min(self._scroll, self._max_scroll())
        self._sync_fade()
        self._sync_fx()
        self._sync_sc_expiry()
        self._request_repaint()

    def _on_avatar_loaded(self, url: str, pixmap: QPixmap) -> None:
        if pixmap.isNull() or not self._cfg.appearance.show_avatar:
            return
        self._asset_refresh_ids.update(item.msg.msg_id for item in self._items if item.msg.face == url)
        self._schedule_asset_refresh()

    def _on_emote_loaded(self, url: str, pixmap: QPixmap) -> None:
        """礼物图或表情图到位后，按既有绘制预算补图。"""
        if pixmap.isNull():
            return
        show_emotes = self._cfg.appearance.show_emotes
        direct_hits: list[int] = []
        inline_hits: list[int] = []
        for index, item in enumerate(self._items):
            if item.msg.gift_icon_url == url or (show_emotes and item.msg.emoji_img_url == url):
                direct_hits.append(index)
            elif show_emotes and any(emote.url == url for emote in item.msg.emotes.values()):
                inline_hits.append(index)
        for index in direct_hits + inline_hits[-MAX_REPAINT_ON_ASSET:]:
            self._asset_refresh_ids.add(self._items[index].msg.msg_id)
        self._schedule_asset_refresh()

    def _schedule_asset_refresh(self) -> None:
        if self._asset_refresh_ids and self._is_displayed() and not self._drain_timer.isActive():
            self._drain_timer.start()

    def _refresh_assets(self, budget: int) -> tuple[int, bool]:
        """头像和表情图沿用实时列表的分帧渲染预算。"""
        attempts = 0
        changed = False
        for index in range(len(self._items) - 1, -1, -1):
            item = self._items[index]
            msg_id = item.msg.msg_id
            if msg_id not in self._asset_refresh_ids:
                continue
            self._asset_refresh_ids.discard(msg_id)
            attempts += 1
            new_item = self._render(item.msg)
            if new_item is not None:
                self._items[index] = self._keep_born(item, new_item)
                self._by_id[msg_id] = new_item
                changed = True
            if attempts >= budget:
                break
        return attempts, changed
