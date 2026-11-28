"""粉丝牌绘制：大航海牌（锚图标内切于胶囊）与普通牌（纯胶囊）。

配色与几何按 B 站直播间实际样式还原：
- 大航海牌：整条是一个连续胶囊，左端内部是一个与胶囊内壁相切（内切）的圆盘，
  圆盘直径＝胶囊内高，内部亮蓝径向渐变 + 白色船锚，读起来是「胶囊里嵌了图标」
  而不是「圆贴在胶囊外面」
- 普通牌：纯胶囊，底色固定（默认取外观设置里的粉丝牌颜色），
  不随发弹幕的人变化，也不会因为 B 站下发的颜色缺省而被随机染色

所有图形用 QPainterPath / QRadialGradient 现场绘制，不依赖外部图片。
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from ..models import DanmakuMessage
from .theme import make_font

# 普通粉丝牌的固定底色（外观设置里的默认值，也用于配置缺省时兜底）
DEFAULT_MEDAL_COLOR = "#5C94FC"

# 等级数字与勋章名的字身高度，分别占胶囊高度的比例
NUM_HEIGHT_RATIO = 0.70
NAME_HEIGHT_RATIO = 0.56
# 名字与数字之间的固定间隙（胶囊高度的倍数）
NAME_NUM_GAP = 0.16

# 大航海牌配色：胶囊亮/中/暗 + 描边 + 圆内亮/中/暗 + 外圈描边
GUARD_SKINS: dict[int, dict[str, str]] = {
    3: {  # 舰长：深蓝圆盘 + 微蓝白锚；胶囊比圆盘提亮一档，靠明度分层而非同色糊在一起
        "pill": "#4E70B8",
        "pill_light": "#7394D6",
        "pill_dark": "#355093",
        "border": "#A6BCE8",
        "circle_light": "#33539E",
        "circle_mid": "#1F3672",
        "circle_dark": "#0D1B44",
        "ring": "#7C9BD0",
    },
    2: {  # 提督
        "pill": "#4A3E92",
        "pill_light": "#6E60B4",
        "pill_dark": "#2F2666",
        "border": "#8A7BC0",
        "circle_light": "#9A7BE8",
        "circle_mid": "#7A5AD6",
        "circle_dark": "#41248C",
        "ring": "#B9A6DE",
    },
    1: {  # 总督：皇冠金红系（不是普通红，金边 + 鎏金圆盘才配得上顶档）
        "pill": "#8E3324",
        "pill_light": "#C4552E",
        "pill_dark": "#53190F",
        "border": "#F0C766",
        "circle_light": "#FFE9A0",
        "circle_mid": "#F0B83C",
        "circle_dark": "#B56412",
        "ring": "#FFD878",
    },
}

# 用户等级牌固定配色（浅蓝胶囊 + 白色 ∨ 与数字），不按等级换色
LEVEL_BADGE_COLOR = "#A9C7F2"

# 舰长船锚：不是纯白，而是「大部分白 + 一点点蓝」的冰蓝白，压在深蓝圆盘上更立体
CAPTAIN_ANCHOR_COLOR = "#E9F1FF"

# 大航海牌动态特效的节拍（秒）
FX_SWEEP_PERIOD = 3.1   # 斜向流光完整走一趟的周期
FX_SWEEP_DUTY = 0.74    # 其中真正在扫的比例，剩下的时间留白（不然一直动会吵）
FX_BREATH_PERIOD = 2.7  # 内壁亮边呼吸周期
FX_ORBIT_PERIOD = 4.6   # 圆盘外沿弧光绕圈的周期
FX_ENTER_DURATION = 0.70  # 舰长入场点亮时长（提督 / 总督在 FX_PROFILES 里另行拉长）

# 三档特效强度，按价格 198 / 1998 / 19998（1:10:100）拉开体感：
# sweeps   流光道数（多道按相位错开，不是同时扫）
# orbits   圆盘外沿弧光圈数（反向旋转）
# sparks   绕圈星点数量
# rays     从圆盘散射的金芒条数（仅总督）
# enter    入场点亮时长（秒）
# glow     内壁呼吸亮度倍率
FX_PROFILES: dict[int, dict[str, float]] = {
    3: {"sweeps": 1, "orbits": 1, "enter": 0.70, "sparks": 0, "rays": 0, "glow": 1.00},
    2: {"sweeps": 2, "orbits": 1, "enter": 1.05, "sparks": 10, "rays": 0, "glow": 1.35},
    1: {"sweeps": 3, "orbits": 2, "enter": 1.45, "sparks": 18, "rays": 6, "glow": 1.80},
}

# 流光亮芯：舰长冷白、提督银紫、总督鎏金
FX_SWEEP_CORE: dict[int, QColor] = {
    3: QColor(255, 255, 255, 200),
    2: QColor(244, 236, 255, 215),
    1: QColor(255, 234, 170, 230),
}


def medal_color(base: str = "") -> QColor:
    """普通牌底色：固定颜色，不读取每条弹幕的 medal_color。

    之前按 `uid + 勋章名` 散列取色，同一直播间不同观众会拿到不同底色；
    现在统一用外观设置里的颜色，缺省回落到 DEFAULT_MEDAL_COLOR。
    """
    color = QColor(base) if base else QColor()
    if color.isValid():
        return color
    return QColor(DEFAULT_MEDAL_COLOR)


def medal_label(msg: DanmakuMessage) -> str:
    name = msg.medal_name.strip()
    if not name:
        return str(msg.medal_level)
    return f"{name} {msg.medal_level}"


def _label_parts(msg: DanmakuMessage) -> tuple[str, str]:
    """把「名字 等级」拆成两段：名字（粗体）+ 数字（更大更粗）。"""
    return msg.medal_name.strip(), str(msg.medal_level)


def _fit_font(
    family: str,
    height: float,
    ratio: float,
    black: bool = False,
    sample: str = "0",
) -> QFont:
    """挑一个像素字号，使其字身（墨迹）高度最接近 ratio × 胶囊高度。

    make_font 会把像素字号取整，所以直接按比例乘会漂，必须量一次墨迹再反算。
    """
    target = height * ratio

    def build(size: float) -> tuple[QFont, float]:
        font = make_font(family, size, bold=True)
        if black:
            font.setWeight(QFont.Black)
        ink = QFontMetricsF(font).tightBoundingRect(sample).height()
        return font, ink

    start = max(8.0, min(height * 0.95, height * 1.45))
    _, ink0 = build(start)
    est = start * (target / ink0) if ink0 > 0.5 else start
    best_font, best_err = None, float("inf")
    for delta in (-2, -1, 0, 1, 2):
        size = max(8.0, min(est + delta, height * 1.45))
        font, ink = build(size)
        if ink <= 0.5:
            continue
        err = abs(ink - target)
        if err < best_err:
            best_font, best_err = font, err
    return best_font or build(start)[0]


def _medal_font(family: str, height: float) -> QFont:
    return _fit_font(family, height, NAME_HEIGHT_RATIO, sample="M国")


def _medal_num_font(family: str, height: float) -> QFont:
    """等级数字字体：字身高度 = 胶囊高度的 7/10，字重拉到 Black。"""
    return _fit_font(family, height, NUM_HEIGHT_RATIO, black=True, sample="0")


def _num_stroke(height: float) -> float:
    """数字描边宽度，用来在字重之外再补一点厚度（不依赖字体本身有 Black 字重）。"""
    return max(0.4, height * 0.030)


def _label_width(msg: DanmakuMessage, family: str, height: float) -> float:
    """文字段总宽（名字 + 间隙 + 数字 + 数字描边余量），测量与绘制共用。"""
    name, number = _label_parts(msg)
    total = 0.0
    if name:
        total += QFontMetricsF(_medal_font(family, height)).horizontalAdvance(name)
        total += height * NAME_NUM_GAP
    total += QFontMetricsF(_medal_num_font(family, height)).horizontalAdvance(number)
    total += _num_stroke(height)
    return total


def _draw_medal_label(
    painter: QPainter,
    x: float,
    y: float,
    height: float,
    msg: DanmakuMessage,
    family: str,
    color: QColor,
) -> None:
    """先画名字，再画放大到 7/10 胶囊高的数字。两段各自按墨迹垂直居中。"""
    name, number = _label_parts(msg)
    cursor = x

    if name:
        name_font = _medal_font(family, height)
        metrics = QFontMetricsF(name_font)
        ink = metrics.tightBoundingRect(name)
        baseline = y + (height - ink.height()) / 2.0 - ink.top()
        painter.setFont(name_font)
        painter.setPen(color)
        painter.drawText(QPointF(cursor, baseline), name)
        cursor += metrics.horizontalAdvance(name) + height * NAME_NUM_GAP

    num_font = _medal_num_font(family, height)
    # 先以基线 0 建立字形路径，再整体平移到胶囊垂直居中位置
    path = QPainterPath()
    path.addText(QPointF(0.0, 0.0), num_font, number)
    bounds = path.boundingRect()
    dy = y + (height - bounds.height()) / 2.0 - bounds.top()
    path.translate(cursor - bounds.left(), dy)
    painter.setBrush(color)
    painter.setPen(
        QPen(color, _num_stroke(height), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    )
    painter.drawPath(path)
    painter.setBrush(Qt.NoBrush)


def _level_font(family: str, height: float) -> QFont:
    return make_font(family, max(8, height * 0.58), bold=True)


# ----------------------------------------------------------------------
# 粉丝牌
# ----------------------------------------------------------------------
def measure_medal(msg: DanmakuMessage, family: str, height: float) -> float:
    """粉丝牌总宽度。height 即胶囊高度。"""
    text_w = _label_width(msg, family, height)
    if msg.guard_level:
        # 左端图标区占 1 个胶囊高，文字从略过圆盘右弧处起排
        return height * 1.16 + text_w + height * 0.42
    return height * 0.30 + text_w + height * 0.40


def draw_medal(
    painter: QPainter,
    x: float,
    y: float,
    height: float,
    msg: DanmakuMessage,
    family: str,
    base_color: str = "",
) -> float:
    """绘制粉丝牌，返回占用宽度。base_color 为普通牌的固定底色。"""
    if msg.guard_level:
        return _draw_guard_medal(painter, x, y, height, msg, family)
    return _draw_plain_medal(painter, x, y, height, msg, family, base_color)


def draw_guard_disc(
    painter: QPainter,
    disc: QRectF,
    height: float,
    guard_level: int,
    skin: dict[str, str] | None = None,
) -> None:
    """大航海牌左端内切圆盘的底色。

    舰长：上深下浅的顺滑过渡（顶暗蓝 → 中蓝 → 底亮蓝），保留上下层次又不生硬。
    提督 / 总督：偏左上的径向高光（不变）。
    """
    skin = skin or GUARD_SKINS.get(guard_level, GUARD_SKINS[3])
    if guard_level == 3:
        light = QColor(skin["circle_light"])
        mid = QColor(skin["circle_mid"])
        dark = QColor(skin["circle_dark"])
        grad = QLinearGradient(
            QPointF(disc.center().x(), disc.top()),
            QPointF(disc.center().x(), disc.bottom()),
        )
        grad.setColorAt(0.00, dark)
        grad.setColorAt(0.22, dark)
        grad.setColorAt(0.50, mid)
        grad.setColorAt(0.78, light.lighter(150))
        grad.setColorAt(1.00, light.lighter(150))
    else:
        grad = QRadialGradient(
            QPointF(disc.center().x() - height * 0.06, disc.center().y() - height * 0.12),
            height * 0.58,
        )
        grad.setColorAt(0.0, QColor(skin["circle_light"]).lighter(110))
        grad.setColorAt(0.50, QColor(skin["circle_mid"]))
        grad.setColorAt(1.0, QColor(skin["circle_dark"]))
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(grad))
    painter.drawEllipse(disc)


def _draw_guard_medal(
    painter: QPainter,
    x: float,
    y: float,
    height: float,
    msg: DanmakuMessage,
    family: str,
) -> float:
    """大航海牌：整条胶囊 + 左端内切圆盘图标。"""
    skin = GUARD_SKINS.get(msg.guard_level, GUARD_SKINS[3])
    total = measure_medal(msg, family, height)
    radius = height / 2.0
    pill_rect = QRectF(x, y, total, height)
    border = max(0.9, height * 0.040)

    # ---- 胶囊（整条一个形状，不拆成「圆 + 长条」）----
    pill_path = QPainterPath()
    pill_path.addRoundedRect(pill_rect, radius, radius)
    # 胶囊也做明显渐变：顶部柔光 → 本色 → 底部压暗，四段色阶把层次拉开
    gradient = QLinearGradient(
        pill_rect.topLeft() + QPointF(0.0, -pill_rect.height() * 0.10),
        pill_rect.bottomLeft() + QPointF(0.0, pill_rect.height() * 0.16),
    )
    gradient.setColorAt(0.00, QColor(skin["pill_light"]).lighter(122))
    gradient.setColorAt(0.18, QColor(skin["pill_light"]))
    gradient.setColorAt(0.55, QColor(skin["pill"]))
    gradient.setColorAt(1.00, QColor(skin["pill_dark"]).darker(112))
    painter.fillPath(pill_path, QBrush(gradient))

    # ---- 左端内切圆盘：直径 = 胶囊内高，与胶囊内壁画面相切 ----
    inset = border
    disc = QRectF(x + inset, y + inset, height - inset * 2.0, height - inset * 2.0)
    center = disc.center()
    draw_guard_disc(painter, disc, height, msg.guard_level, skin)

    # 圆盘与胶囊内壁之间的极细亮环，强化「贴边内切」的观感
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(skin["ring"]), max(0.5, height * 0.022)))
    painter.drawEllipse(disc.adjusted(0.6, 0.6, -0.6, -0.6))

    # ---- 等级图标：舰长=单锚 / 提督=星徽锚 / 总督=皇冠 ----
    icon_rect = QRectF(
        center.x() - height * 0.35,
        center.y() - height * 0.39,
        height * 0.70,
        height * 0.78,
    )
    if msg.guard_level == 1:
        # 总督皇冠：奶白冠身 + 深金描边 + 红宝石，落在鎏金圆盘上
        draw_crown(
            painter,
            icon_rect,
            QColor("#FFFDF0"),
            QColor("#7A3D00"),
            QColor("#D9332B"),
        )
    elif msg.guard_level == 2:
        # 提督星徽锚：锚身 + 顶部五角星
        draw_admiral(painter, icon_rect, QColor(255, 255, 255), QColor("#3C3489"))
    else:
        draw_anchor(painter, icon_rect, QColor(CAPTAIN_ANCHOR_COLOR), msg.guard_level)

    # ---- 胶囊描边（最后画，压在圆盘边缘之上，保证轮廓连续）----
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(skin["border"]), border))
    painter.drawPath(pill_path)

    # ---- 文字 ----
    text_x = x + height * 1.14
    _draw_medal_label(
        painter, text_x, y, height, msg, family, QColor(255, 255, 255)
    )
    return total


def draw_guard_fx(
    painter: QPainter,
    rect: QRectF,
    guard_level: int = 3,
    phase: float = 0.0,
    age: float = 99.0,
) -> None:
    """在已画好的大航海牌上叠加动态特效（每帧现画，不写进离屏 pixmap）。

    rect   胶囊所在的窗口坐标矩形
    phase  动画时钟（秒），由弹幕列表统一驱动
    age    该条弹幕从出现到现在的秒数，用于入场点亮

    效果都裁剪在胶囊内部，不会溢出到弹幕背景上。按 guard_level 分三档（1:10:100）：
    1. 入场点亮：舰长 0.70s / 提督 1.05s / 总督 1.45s，总督额外扩散金环
    2. 金芒散射：仅总督，从圆盘向外发散的短金线
    3. 斜向流光：舰长 1 道 / 提督 2 道 / 总督 3 道，错开相位，颜色冷白→银紫→鎏金
    4. 星点绕圈：仅提督(10，带短拖尾) / 总督(18)，沿圆盘外沿闪烁旋转
    5. 内壁亮边：明暗呼吸，亮度按 1.00 / 1.35 / 1.80 放大
    6. 圆盘弧光：舰长、提督 1 圈；总督 2 圈反向旋转
    """
    height = rect.height()
    if height < 8.0 or rect.width() < height * 0.5:
        return
    skin = GUARD_SKINS.get(guard_level, GUARD_SKINS[3])
    radius = height / 2.0
    border = max(0.9, height * 0.040)
    pill = QPainterPath()
    pill.addRoundedRect(rect, radius, radius)

    painter.save()
    # 与已有裁剪（比如顶部淡出）求交，特效永远不越出胶囊
    painter.setClipPath(pill, Qt.IntersectClip)
    painter.setRenderHint(QPainter.Antialiasing, True)

    profile = FX_PROFILES.get(guard_level, FX_PROFILES[3])

    # 内切圆盘（入场点亮 / 星点绕圈 / 弧光共用）
    inset = border + height * 0.06
    disc = QRectF(
        rect.left() + inset,
        rect.top() + inset,
        height - inset * 2.0,
        height - inset * 2.0,
    )
    disc_c = disc.center()

    # ---- 1. 入场：圆盘点亮（档位越高越久，总督附带一圈扩散金环）----
    enter = float(profile["enter"])
    if 0.0 <= age < enter:
        k = 1.0 - age / enter
        flash = (
            QColor(255, 236, 170, int(135 * k * k))
            if guard_level == 1
            else QColor(255, 255, 255, int(105 * k * k))
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(flash)
        painter.drawEllipse(disc)
        if guard_level == 1:
            grow = age / enter
            r = disc.width() * (0.48 + grow * 1.15)
            pulse = QColor(255, 214, 120, int(155 * (1.0 - grow)))
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(pulse, max(1.0, height * 0.09)))
            painter.drawEllipse(disc_c, r, r)

    # ---- 2. 总督专属：从圆盘向外散射的金芒 ----
    rays = int(profile["rays"])
    if rays:
        ray_k = 0.5 + 0.5 * math.cos(2.0 * math.pi * phase / 1.9)
        for i in range(rays):
            ang = 2.0 * math.pi * i / rays + phase * 0.35
            inner_r = disc.width() * 0.44
            outer_r = inner_r + height * (0.20 + 0.22 * ray_k)
            dx, dy = math.cos(ang), math.sin(ang)
            alpha = int(20 + 50 * ray_k)
            painter.setPen(
                QPen(
                    QColor(255, 216, 130, alpha),
                    max(0.8, height * 0.042),
                    Qt.SolidLine,
                    Qt.RoundCap,
                )
            )
            painter.drawLine(
                QPointF(disc_c.x() + dx * inner_r, disc_c.y() + dy * inner_r),
                QPointF(disc_c.x() + dx * outer_r, disc_c.y() + dy * outer_r),
            )

    # ---- 3. 斜向流光：道数按档位递增，彼此错开相位（不是一起扫）----
    sweeps = int(profile["sweeps"])
    core = FX_SWEEP_CORE.get(guard_level, FX_SWEEP_CORE[3])
    travel = rect.width() + height * 1.3
    for i in range(sweeps):
        p = (phase / FX_SWEEP_PERIOD + i / sweeps) % 1.0
        if p >= FX_SWEEP_DUTY:
            continue
        q = p / FX_SWEEP_DUTY  # 匀速扫过，缓入缓出会让光带在两端磨蹭
        cx = rect.left() - height * 0.65 + travel * q
        band = height * max(0.22, 0.46 - i * 0.07)  # 多道时逐道收窄，避免糊成白雾
        edge = QColor(core)
        edge.setAlpha(0)
        mid = QColor(core)
        mid.setAlpha(int(core.alpha() * 0.22))
        grad = QLinearGradient(-band, 0.0, band, 0.0)
        grad.setColorAt(0.00, edge)
        grad.setColorAt(0.34, mid)
        grad.setColorAt(0.46, core)
        grad.setColorAt(0.50, core.lighter(115))
        grad.setColorAt(0.54, core)
        grad.setColorAt(0.66, mid)
        grad.setColorAt(1.00, edge)
        painter.save()
        painter.translate(cx, rect.center().y())
        painter.rotate(-16.0)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawRect(QRectF(-band, -height * 2.0, band * 2.0, height * 4.0))
        painter.restore()

    # ---- 4. 提督 / 总督：圆盘外沿星点绕圈 ----
    sparks = int(profile["sparks"])
    if sparks and disc.width() > 4.0:
        orbit_r = disc.width() * 0.50
        spark_color = (
            QColor(255, 236, 175) if guard_level == 1 else QColor(238, 228, 255)
        )
        for i in range(sparks):
            ang = 2.0 * math.pi * (i / sparks - phase / FX_ORBIT_PERIOD)
            sx = disc_c.x() + math.cos(ang) * orbit_r
            sy = disc_c.y() + math.sin(ang) * orbit_r
            flick = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(phase * 5.0 + i * 1.7))
            c = QColor(spark_color)
            c.setAlpha(int(95 + 125 * flick))
            r = height * (0.035 + 0.020 * flick)
            if guard_level == 2:
                # 提督专属短拖尾：星点沿角度递减方向运行，尾迹留在角度更大的一侧
                tail_ang = ang + 0.40
                tx = disc_c.x() + math.cos(tail_ang) * orbit_r
                ty = disc_c.y() + math.sin(tail_ang) * orbit_r
                trail = QColor(c)
                trail.setAlpha(int(c.alpha() * 0.40))
                painter.setBrush(Qt.NoBrush)
                painter.setPen(
                    QPen(trail, max(0.7, r * 0.70), Qt.SolidLine, Qt.RoundCap)
                )
                painter.drawLine(QPointF(tx, ty), QPointF(sx, sy))
            painter.setBrush(c)
            painter.setPen(Qt.NoPen)
            painter.drawPath(_star_path(sx, sy, r, r * 0.34, points=4, rotation=0.0))

    # ---- 5. 内壁亮边呼吸：亮度按档位放大 ----
    k = 0.5 - 0.5 * math.cos(2.0 * math.pi * phase / FX_BREATH_PERIOD)
    glint = QColor(skin["ring"])
    glint.setAlpha(int((26 + 72 * k) * float(profile["glow"])))
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(glint, max(0.8, height * 0.14)))
    painter.drawPath(pill)

    # ---- 6. 圆盘外沿弧光绕圈：总督双环反向旋转 ----
    orbits = int(profile["orbits"])
    for ring_index in range(orbits):
        r = disc.width() * (0.50 if ring_index == 0 else 0.36)
        if r <= 2.0:
            continue
        direction = 1.0 if ring_index == 0 else -1.0
        angle = -(direction * phase / FX_ORBIT_PERIOD * 360.0) % 360.0
        cone = QConicalGradient(disc_c, angle)
        head = (
            QColor(255, 224, 150, 225)
            if ring_index == 1
            else QColor(255, 255, 255, 232)
        )
        tail = QColor(skin["ring"])
        tail.setAlpha(110)
        clear = QColor(255, 255, 255, 0)
        cone.setColorAt(0.00, head)
        cone.setColorAt(0.07, tail)
        cone.setColorAt(0.16, clear)
        cone.setColorAt(0.84, clear)
        cone.setColorAt(0.93, tail)
        cone.setColorAt(1.00, head)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(
            QPen(QBrush(cone), max(1.0, height * 0.10), Qt.SolidLine, Qt.RoundCap)
        )
        painter.drawEllipse(disc_c, r, r)

    painter.restore()


def _draw_plain_medal(
    painter: QPainter,
    x: float,
    y: float,
    height: float,
    msg: DanmakuMessage,
    family: str,
    base_color: str = "",
) -> float:
    """普通牌：纯色胶囊，底色固定，不随发送者变化。"""
    total = measure_medal(msg, family, height)
    rect = QRectF(x, y, total, height)
    radius = height / 2.0
    base = medal_color(base_color)

    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    gradient = QLinearGradient(
        rect.topLeft() + QPointF(0.0, -rect.height() * 0.10),
        rect.bottomLeft() + QPointF(0.0, rect.height() * 0.16),
    )
    gradient.setColorAt(0.00, base.lighter(135))
    gradient.setColorAt(0.20, base.lighter(115))
    gradient.setColorAt(0.55, base)
    gradient.setColorAt(1.00, base.darker(118))
    painter.fillPath(path, QBrush(gradient))

    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(base.lighter(155), max(0.9, height * 0.04)))
    painter.drawPath(path)

    _draw_medal_label(
        painter,
        x + height * 0.34,
        y,
        height,
        msg,
        family,
        QColor(255, 255, 255),
    )
    return total


# ----------------------------------------------------------------------
# 船锚
# ----------------------------------------------------------------------
def draw_anchor(
    painter: QPainter,
    rect: QRectF,
    color: QColor,
    guard_level: int = 3,
) -> None:
    """船锚（舰长版）：圆环 + 横杆 + U 形锚爪 + 中轴带脊剑尖，整体左打光立体。

    - 全局打光来自左侧：所有部件统一用「左亮右暗」的横向渐变，立体方向一致。
    - 圆环、锚爪用渐变笔触描边；横杆用渐变填充。
    - 中轴剑身拆成左受光面 / 右背光面 + 正中亮脊，脊落在明暗交界，尖端伸出圆盘。
    - 提督/总督不走这里。
    """
    w, h = rect.width(), rect.height()
    cx = rect.center().x()
    stroke = max(1.0, h * 0.155)
    if guard_level == 1:
        stroke *= 1.14
    elif guard_level == 2:
        stroke *= 1.07

    # 全局打光渐变：光源在左 → 左缘受光高光，右缘落入背光阴影
    light = QLinearGradient(rect.left(), 0.0, rect.right(), 0.0)
    light.setColorAt(0.00, color.lighter(150))   # 左缘高光
    light.setColorAt(0.26, color.lighter(112))
    light.setColorAt(0.60, color)                # 本色
    light.setColorAt(1.00, color.darker(132))    # 右缘阴影
    light_brush = QBrush(light)

    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)

    # 顶部空心圆环（渐变描边，左亮右暗）
    ring_r = h * 0.118
    ring_cy = rect.top() + ring_r
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(light_brush, stroke * 0.82, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawEllipse(QPointF(cx, ring_cy), ring_r, ring_r)

    # 底部 U 形锚爪（渐变描边）
    painter.setPen(QPen(light_brush, stroke, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
    arc_w = w * 0.86
    arc_h = h * 0.48
    arc = QRectF(cx - arc_w / 2.0, rect.bottom() - arc_h, arc_w, arc_h)
    painter.drawArc(arc, 193 * 16, 154 * 16)
    painter.setPen(Qt.NoPen)

    # 两端锐利倒钩：从 U 形爪端向外上方挑出的三角尖，尖端接近圆盘边缘、
    # 高度约与横杆齐平——即参考图红圈标注的尖锐感。底边压在 U 爪端点上连成一体。
    for sign in (-1, 1):
        # U 弧端点在 (±0.42w, bottom-0.186h)：底边两点压住弧端连成一体，
        # 尖端朝上外、接近圆盘边缘且约与横杆齐平——还原参考图饱满的三角钩尖。
        apex = QPointF(cx + sign * w * 0.60, rect.bottom() - h * 0.58)
        base_inner = QPointF(cx + sign * w * 0.26, rect.bottom() - h * 0.10)
        base_outer = QPointF(cx + sign * w * 0.52, rect.bottom() - h * 0.06)
        fluke = QPainterPath()
        fluke.moveTo(base_inner)
        fluke.lineTo(apex)
        fluke.lineTo(base_outer)
        fluke.closeSubpath()
        painter.fillPath(fluke, light_brush)

    # ---- 中轴连续剑身：竖杆 → 剑肩 → 剑尖，整根带脊，左亮右暗 ----
    shaft_top = ring_cy + ring_r * 0.95      # 上接圆环
    narrow_bottom = rect.top() + h * 0.68    # 竖杆保持细宽到这里
    shoulder_y = rect.top() + h * 0.80       # 剑身展开到最宽
    blade_bottom = rect.bottom() - h * 0.03  # 剑身最宽段的末端
    tip_y = rect.top() + h * 1.18            # 尖端伸出圆盘下沿
    blade_w = stroke * 1.55                  # 剑身宽度（比竖杆略宽）

    # 底色先铺满整根剑身，避免两半之间露缝
    spine = QPainterPath()
    spine.moveTo(cx - stroke / 2.0, shaft_top)
    spine.lineTo(cx - stroke / 2.0, narrow_bottom)
    spine.lineTo(cx - blade_w / 2.0, shoulder_y)
    spine.lineTo(cx - blade_w / 2.0, blade_bottom)
    spine.lineTo(cx, tip_y)
    spine.lineTo(cx + blade_w / 2.0, blade_bottom)
    spine.lineTo(cx + blade_w / 2.0, shoulder_y)
    spine.lineTo(cx + stroke / 2.0, narrow_bottom)
    spine.lineTo(cx + stroke / 2.0, shaft_top)
    spine.closeSubpath()
    painter.setPen(Qt.NoPen)
    painter.fillPath(spine, color)

    # 左受光面（朝光源，提亮）
    left_face = QPainterPath()
    left_face.moveTo(cx, shaft_top)
    left_face.lineTo(cx - stroke / 2.0, shaft_top)
    left_face.lineTo(cx - stroke / 2.0, narrow_bottom)
    left_face.lineTo(cx - blade_w / 2.0, shoulder_y)
    left_face.lineTo(cx - blade_w / 2.0, blade_bottom)
    left_face.lineTo(cx, tip_y)
    left_face.closeSubpath()
    lit = QColor(color)
    lit = lit.lighter(128)
    lit.setAlpha(195)
    painter.fillPath(left_face, lit)

    # 右背光面（背离光源，压暗）——与左面在正中形成明暗交界
    right_face = QPainterPath()
    right_face.moveTo(cx, shaft_top)
    right_face.lineTo(cx + stroke / 2.0, shaft_top)
    right_face.lineTo(cx + stroke / 2.0, narrow_bottom)
    right_face.lineTo(cx + blade_w / 2.0, shoulder_y)
    right_face.lineTo(cx + blade_w / 2.0, blade_bottom)
    right_face.lineTo(cx, tip_y)
    right_face.closeSubpath()
    shade = QColor(color)
    shade = shade.darker(138)
    shade.setAlpha(165)
    painter.fillPath(right_face, shade)

    # 中脊提亮：一条细亮脊正好压在左右明暗交界上，从竖杆顶端贯通到剑尖
    ridge_w = stroke * 0.11
    ridge = QPainterPath()
    ridge.moveTo(cx - ridge_w, shaft_top)
    ridge.lineTo(cx - ridge_w * 0.55, tip_y - h * 0.05)
    ridge.lineTo(cx, tip_y)
    ridge.lineTo(cx + ridge_w * 0.55, tip_y - h * 0.05)
    ridge.lineTo(cx + ridge_w, shaft_top)
    ridge.closeSubpath()
    bright = QColor(color)
    bright = bright.lighter(200)
    bright.setAlpha(235)
    painter.fillPath(ridge, bright)

    # 横杆最后画，压在中轴之上，同样左亮右暗；脊线在横杆上下都可见
    bar_y = shaft_top + h * 0.13
    bar = QPainterPath()
    bar.addRoundedRect(
        QRectF(cx - w * 0.30, bar_y, w * 0.60, stroke * 0.90),
        stroke / 2.0,
        stroke / 2.0,
    )
    painter.fillPath(bar, light_brush)

    painter.restore()


# ----------------------------------------------------------------------
# 提督 / 总督专用图标
# ----------------------------------------------------------------------
def _star_path(
    cx: float,
    cy: float,
    r_outer: float,
    r_inner: float,
    points: int = 5,
    rotation: float = -90.0,
) -> QPainterPath:
    """正多角星路径，默认尖角朝上。"""
    path = QPainterPath()
    for i in range(points * 2):
        ang = math.radians(rotation + i * 180.0 / points)
        radius = r_outer if i % 2 == 0 else r_inner
        px = cx + math.cos(ang) * radius
        py = cy + math.sin(ang) * radius
        if i == 0:
            path.moveTo(px, py)
        else:
            path.lineTo(px, py)
    path.closeSubpath()
    return path


def _starflare_path(
    cx: float,
    cy: float,
    r_long: float,
    r_short: float,
    inner: float,
) -> QPainterPath:
    """八芒星：上下左右四道长芒，斜向四道短芒，主尖朝上。"""
    path = QPainterPath()
    for i in range(16):
        ang = math.radians(-90.0 + i * 22.5)
        if i % 4 == 0:
            radius = r_long
        elif i % 4 == 2:
            radius = r_short
        else:
            radius = inner
        px = cx + math.cos(ang) * radius
        py = cy + math.sin(ang) * radius
        if i == 0:
            path.moveTo(px, py)
        else:
            path.lineTo(px, py)
    path.closeSubpath()
    return path


def draw_admiral(
    painter: QPainter,
    rect: QRectF,
    color: QColor,
    accent: QColor,
) -> None:
    """提督：八芒宝石星铺底 + 白色船锚叠在前（参考 B 站提督徽章）。

    星的每个芒由「亮面 + 暗面」两片三角构成，明暗交替得到宝石切面的立体感；
    白色船锚带深紫描边压在星上，顶部圆环里嵌一颗紫宝石。
    """
    w, h = rect.width(), rect.height()
    c = rect.center()
    cx, cy = c.x(), c.y()

    edge = QColor(accent)                 # 深紫描边 #3C3489
    facet_light = QColor(210, 180, 250)   # 切面亮紫
    facet_dark = QColor(126, 78, 208)     # 切面暗紫
    facet_mid = QColor(160, 110, 232)     # 切面过渡紫
    hub = QColor(155, 107, 224)           # 星心圆盘

    # 星芒加长：长芒略微顶出内切圆盘，做出参考图那种星尖外扩的张扬感
    r_long = h * 0.70
    r_short = h * 0.50
    r_inner = h * 0.23

    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)

    # ---- 1. 八芒星外形：4 长 4 短尖角，深紫填充 + 描边 ----
    star = QPainterPath()
    for i in range(16):
        ang = math.radians(-90.0 + i * 22.5)
        if i % 2 == 0:
            r = r_long if (i // 2) % 2 == 0 else r_short
        else:
            r = r_inner
        px = cx + math.cos(ang) * r
        py = cy + math.sin(ang) * r
        if i == 0:
            star.moveTo(px, py)
        else:
            star.lineTo(px, py)
    star.closeSubpath()
    painter.fillPath(star, QBrush(facet_dark))
    painter.setPen(QPen(edge, max(0.7, h * 0.032), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawPath(star)

    # ---- 2. 每个芒切两片：中心→内凹→尖（亮），中心→尖→内凹（暗）----
    painter.setPen(Qt.NoPen)
    for i in range(8):
        tip_ang = math.radians(-90.0 + i * 45.0)
        left_ang = tip_ang - math.radians(22.5)
        right_ang = tip_ang + math.radians(22.5)
        r_tip = r_long if i % 2 == 0 else r_short
        tip = QPointF(cx + math.cos(tip_ang) * r_tip, cy + math.sin(tip_ang) * r_tip)
        left = QPointF(cx + math.cos(left_ang) * r_inner, cy + math.sin(left_ang) * r_inner)
        right = QPointF(cx + math.cos(right_ang) * r_inner, cy + math.sin(right_ang) * r_inner)

        face = QPainterPath()
        face.moveTo(cx, cy)
        face.lineTo(left)
        face.lineTo(tip)
        face.closeSubpath()
        painter.fillPath(face, QBrush(facet_light if i % 2 == 0 else facet_mid))

        face = QPainterPath()
        face.moveTo(cx, cy)
        face.lineTo(tip)
        face.lineTo(right)
        face.closeSubpath()
        painter.fillPath(face, QBrush(facet_dark))

    # ---- 3. 星心圆盘：盖住切面交汇点，给锚环一个依托 ----
    painter.setBrush(QBrush(hub))
    painter.setPen(QPen(edge, max(0.5, h * 0.022)))
    painter.drawEllipse(QPointF(cx, cy), h * 0.20, h * 0.20)

    # ---- 4. 白色船锚叠在星上 ----
    scale = 1.02
    # 只拉长竖杆：顶端连同圆环上移，底端（连着锚爪）保持原位
    shaft_extend = h * 0.13
    ring_r = h * 0.105 * scale
    ring_cy = cy - h * 0.19 * scale - shaft_extend
    shaft_top = ring_cy + ring_r * 0.72
    shaft_bottom = cy + h * 0.34 * scale
    shaft_w = max(1.0, h * 0.115 * scale)
    bar_y = shaft_top + h * 0.11 * scale
    bar_w = w * 0.56 * scale
    bar_h = shaft_w * 0.85
    claw_w = w * 0.76 * scale
    claw_h = h * 0.42 * scale
    claw = QRectF(cx - claw_w / 2.0, shaft_bottom - claw_h, claw_w, claw_h)

    body = QColor(248, 244, 255)
    anchor = QPainterPath()
    anchor.addEllipse(QPointF(cx, ring_cy), ring_r, ring_r)
    anchor.addRoundedRect(
        QRectF(cx - shaft_w / 2.0, shaft_top, shaft_w, shaft_bottom - shaft_top),
        shaft_w / 2.0,
        shaft_w / 2.0,
    )
    anchor.addRoundedRect(
        QRectF(cx - bar_w / 2.0, bar_y, bar_w, bar_h), bar_h / 2.0, bar_h / 2.0
    )
    painter.fillPath(anchor, QBrush(body))
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(edge, max(0.7, h * 0.030), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawPath(anchor)

    # 锚爪：深紫底 + 白色面
    tip_len = shaft_w * 1.45
    left = QPointF(cx - claw_w / 2.0 + shaft_w * 0.35, shaft_bottom - claw_h * 0.18)
    right = QPointF(cx + claw_w / 2.0 - shaft_w * 0.35, shaft_bottom - claw_h * 0.18)
    painter.setPen(QPen(edge, shaft_w * 1.20, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
    painter.drawArc(claw, 193 * 16, 154 * 16)
    painter.drawLine(left, left + QPointF(-tip_len * 0.35, -tip_len))
    painter.drawLine(right, right + QPointF(tip_len * 0.35, -tip_len))
    painter.setPen(QPen(body, shaft_w * 0.86, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
    painter.drawArc(claw, 193 * 16, 154 * 16)
    painter.drawLine(left, left + QPointF(-tip_len * 0.35, -tip_len))
    painter.drawLine(right, right + QPointF(tip_len * 0.35, -tip_len))

    # 顶部圆环里的紫宝石
    painter.setBrush(QBrush(QColor(183, 140, 255)))
    painter.setPen(QPen(edge, max(0.5, h * 0.018)))
    painter.drawEllipse(QPointF(cx, ring_cy), ring_r * 0.42, ring_r * 0.42)
    painter.restore()


def draw_crown(
    painter: QPainter,
    rect: QRectF,
    body: QColor,
    edge: QColor,
    gem: QColor,
) -> None:
    """总督：五尖皇冠 + 底带 + 中央红宝石。"""
    w, h = rect.width(), rect.height()
    pad = w * 0.05
    left = rect.left() + pad
    right = rect.right() - pad
    cx = (left + right) / 2.0
    base_y = rect.bottom() - h * 0.04
    band_top = base_y - h * 0.20
    valley_y = band_top - h * 0.06

    # 中间尖最高，左右依次降低
    peaks = [
        (left + (right - left) * i / 4.0, rect.top() + h * ratio)
        for i, ratio in enumerate((0.32, 0.15, 0.03, 0.15, 0.32))
    ]

    outline = QPainterPath()
    outline.moveTo(left, band_top)
    outline.lineTo((left + peaks[0][0]) / 2.0, valley_y)
    for i, (px, py) in enumerate(peaks):
        outline.lineTo(px, py)
        if i < len(peaks) - 1:
            mid = (px + peaks[i + 1][0]) / 2.0
            outline.lineTo(mid, valley_y)
    outline.lineTo((peaks[-1][0] + right) / 2.0, valley_y)
    outline.lineTo(right, band_top)
    outline.lineTo(right, base_y)
    outline.lineTo(left, base_y)
    outline.closeSubpath()

    painter.save()
    painter.setBrush(body)
    painter.setPen(
        QPen(edge, max(0.9, h * 0.052), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    )
    painter.drawPath(outline)

    # 五个尖端的金珠
    bead_r = max(1.0, h * 0.042)
    painter.setBrush(body)
    painter.setPen(QPen(edge, max(0.5, h * 0.026)))
    for px, py in peaks:
        painter.drawEllipse(QPointF(px, py), bead_r, bead_r)

    # 底带与冠身的分界金线
    painter.setPen(QPen(edge, max(0.6, h * 0.030), Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(left + bead_r, band_top), QPointF(right - bead_r, band_top))

    # 中央菱形红宝石
    gem_cy = (band_top + base_y) / 2.0
    gem_r = h * 0.090
    jewel = QPainterPath()
    jewel.moveTo(cx, gem_cy - gem_r)
    jewel.lineTo(cx + gem_r * 0.82, gem_cy)
    jewel.lineTo(cx, gem_cy + gem_r)
    jewel.lineTo(cx - gem_r * 0.82, gem_cy)
    jewel.closeSubpath()
    painter.setBrush(gem)
    painter.setPen(
        QPen(edge, max(0.5, h * 0.026), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    )
    painter.drawPath(jewel)
    painter.restore()


# ----------------------------------------------------------------------
# 用户等级
# ----------------------------------------------------------------------
def measure_level(level: int, family: str, height: float) -> float:
    if level <= 0:
        return 0.0
    metrics = QFontMetricsF(_level_font(family, height))
    num_w = metrics.horizontalAdvance(str(level))
    return height * 0.26 + height * 0.46 + height * 0.10 + num_w + height * 0.32


def draw_level(
    painter: QPainter,
    x: float,
    y: float,
    height: float,
    level: int,
    family: str,
) -> float:
    """绘制用户等级胶囊，返回占用宽度。"""
    if level <= 0:
        return 0.0
    width = measure_level(level, family, height)
    rect = QRectF(x, y, width, height)
    radius = height / 2.0
    base = QColor(LEVEL_BADGE_COLOR)

    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    gradient.setColorAt(0.0, base.lighter(116))
    gradient.setColorAt(1.0, base.darker(106))
    painter.fillPath(path, QBrush(gradient))

    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(base.lighter(150), max(0.9, height * 0.045)))
    painter.drawPath(path)

    glyph_w = height * 0.46
    glyph = QRectF(x + height * 0.26, y + height * 0.30, glyph_w, height * 0.42)
    _draw_level_glyph(painter, glyph, QColor(255, 255, 255, 235), height)

    painter.setFont(_level_font(family, height))
    painter.setPen(QColor(255, 255, 255))
    painter.drawText(
        QRectF(
            glyph.right() + height * 0.10,
            y,
            x + width - glyph.right() - height * 0.16,
            height,
        ),
        int(Qt.AlignLeft | Qt.AlignVCenter),
        str(level),
    )
    return width


def _draw_level_glyph(
    painter: QPainter,
    rect: QRectF,
    color: QColor,
    height: float,
) -> None:
    """等级符号：一个下凹的 "∨"。"""
    painter.save()
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(color, max(1.2, height * 0.14), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    path = QPainterPath()
    path.moveTo(rect.left(), rect.top())
    path.lineTo(rect.center().x(), rect.bottom())
    path.lineTo(rect.right(), rect.top())
    painter.drawPath(path)
    painter.restore()
