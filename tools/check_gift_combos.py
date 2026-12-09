"""Check production PageScene gift grouping and supply its frames to the packaged UI check."""

from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ui import page_scene


def native_gift_frames() -> dict:
    # Advance the scene's clocks explicitly. The expiry boundaries need no sleeps.
    app = QCoreApplication.instance() or QCoreApplication([])
    scene = page_scene.PageScene()
    now = 1_900_000_000_000
    instance = "packaged-gift-combos"
    clock = SimpleNamespace(time=lambda: now / 1000, monotonic=lambda: now / 1000)
    changes = []
    scene.changed.connect(changes.extend)

    def deliver(data, platform, advance):
        nonlocal now
        now += advance
        envelope = {"version": 1, "instanceId": instance, "type": "gift", "serverTime": now,
                    "data": data, "platform": platform}
        before = deepcopy(envelope)
        changes.clear()
        scene.accept(envelope)
        assert envelope == before, "gift processing mutated the original server envelope"
        if not changes:
            return None
        assert len(changes) == 1, f"Unexpected number of live gifts for {data['id']}"
        emitted = changes[0]
        assert emitted["data"] == before["data"] and emitted["platform"] == before["platform"]
        return emitted

    def send(receipt, *, actor="user-A", gift_id=123, count=1, unit=30000,
             official_count=None, combo_id="official-A", advance=10):
        data = {"source": "OFFICIAL", "id": receipt, "name": "Viewer", "giftName": "ComboStar",
                "count": count, "price": unit, "paid": True}
        raw = {"msg_id": receipt, "open_id": actor, "gift_id": gift_id, "gift_num": count,
               "gift_name": "ComboStar", "price": unit, "paid": True}
        if official_count is not None:
            data.update(comboId=combo_id, comboCount=official_count)
            raw["combo_info"] = {"combo_id": combo_id, "combo_count": official_count, "combo_base_num": 1}
        return deliver(data, {"cmd": "LIVE_OPEN_PLATFORM_SEND_GIFT", "data": raw}, advance)

    def blive(receipt, **fields):
        # The backend's BLIVECHAT projection has no platform UID. It can carry
        # payment in totalCoin and a visible name/avatar pair for best-effort identity.
        data = {"id": receipt, "source": "BLIVECHAT", "giftName": "Star", "count": 2,
                "name": "Viewer", "avatar": "https://i0.hdslb.com/bfs/face/avatar-a.png",
                "totalCoin": 6000, **fields}
        return deliver(data, {}, 10)

    def check(frame, count, hits, amount):
        combo = frame["giftCombo"]
        assert (combo["count"], combo["hits"], combo["amount"]) == (count, hits, amount), combo
        return combo["key"]

    with patch.object(page_scene, "time", clock):
        scene.accept({"version": 1, "instanceId": instance, "type": "ready", "online": True})
        a = send("local-1")
        key = check(a, "1", 1, 30)
        assert send("local-1") is None, "duplicate receipt counted twice"
        b = send("local-2", advance=1000)
        c = send("local-3", advance=1000)
        assert key == check(b, "2", 2, 60) == check(c, "3", 3, 90)
        assert b["giftCombo"]["upgrade"] and not c["giftCombo"]["upgrade"]
        snapshot = [f for f in scene.snapshot() if (f.get("giftCombo") or {}).get("key") == key]
        assert len(snapshot) == 1 and snapshot[0]["replay"]
        assert check(snapshot[-1], "3", 3, 90) == key

        # Equal display names must not merge different actors or two different gift IDs.
        other_actor = send("actor-change", actor="user-B", advance=0)
        back_to_a = send("local-4", advance=0)
        assert key == check(back_to_a, "4", 4, 120)
        interleaved = [f for f in scene.snapshot() if f["type"] == "gift"]
        assert [f["data"]["id"] for f in interleaved] == ["local-4", "actor-change"], interleaved
        active_notices = [f for f in interleaved if (f.get("noticeEndsAt") or 0) > now]
        assert [f["data"]["id"] for f in active_notices] == ["local-4"]
        other_gift = send("gift-change", gift_id=456)
        delayed = send("late", advance=5001)
        keys = {key, check(other_actor, "1", 1, 30), check(other_gift, "1", 1, 30),
                check(delayed, "1", 1, 30)}
        assert len(keys) == 4, "identity, gift type, or fallback window crossed groups"

        # Arrive mid-combo beyond JS's safe integer range. This packet only proves
        # that its single gift costs 50 yuan; it cannot price all previous gifts.
        first = send("official-1", actor="official-user", official_count="9007199254740993", unit=50000)
        official_key = check(first, "9007199254740993", 1, None)
        second = send("official-2", actor="official-user", official_count="9007199254740994", unit=1000000)
        assert official_key == check(second, "9007199254740994", 2, None)
        assert send("official-2", actor="official-user", official_count="9007199254740994", unit=1000000) is None
        assert send("official-stale", actor="official-user", official_count="9007199254740993", unit=1) is None
        fresh = send("official-new", actor="official-user", official_count="1", advance=5001)
        assert check(fresh, "1", 1, 30) != official_key, "expired official combo kept its count"

        # The first packet can arrive before the platform assigns the official combo ID.
        early = send("pending-first", actor="pending")
        adopted = send("pending-second", actor="pending", official_count=2)
        followup = send("missing-official-again", actor="pending")
        another = send("new-chain", actor="pending", official_count="1", combo_id="official-B")
        assert check(early, "1", 1, 30) == check(adopted, "2", 2, 60)
        assert check(followup, "3", 3, 90) == adopted["giftCombo"]["key"]
        assert check(another, "1", 1, 30) != adopted["giftCombo"]["key"]

        raw_data = {"msg_id": "raw-only", "open_id": "raw-user", "gift_id": 321,
                    "combo_info": {"combo_id": "raw-group", "combo_count": 2, "combo_base_num": 3}}
        raw_only = deliver({"source": "OFFICIAL", "id": "raw-only", "name": "Viewer", "giftName": "Star",
                            "count": 6, "price": 1000, "paid": True},
                           {"cmd": "LIVE_OPEN_PLATFORM_SEND_GIFT", "data": raw_data}, 10)
        check(raw_only, "6", 1, 6)

        bfirst = blive("blive-1")
        bsecond = blive("blive-2", count=3, totalCoin=9000)
        different = blive("blive-another", avatar="https://i0.hdslb.com/bfs/face/avatar-b.png")
        assert check(bfirst, "2", 1, 6) == check(bsecond, "5", 2, 15)
        assert check(different, "2", 1, 6) != bfirst["giftCombo"]["key"]
        assert blive("blive-no-avatar", avatar="")["giftCombo"] is None
        assert check(blive("blive-free", totalCoin=0, totalFreeCoin=4000), "2", 1, None) != bfirst["giftCombo"]["key"]

    return {"local": [a, b, c], "snapshot": snapshot, "official": [first, second],
            "otherActor": other_actor, "backToA": back_to_a, "interleavedReplay": interleaved,
            "pendingOfficial": [early, adopted, followup, another]}


if __name__ == "__main__":
    native_gift_frames()
    print("Native gift receipts, combo periods, exact counts, values and replay verified")
