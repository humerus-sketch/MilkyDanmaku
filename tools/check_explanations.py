"""Check per-message Gemini conversations and their four built-in renderers without contacting Google."""

import json
from unittest.mock import Mock, patch


def check_gemini_conversations():
    from PySide6.QtCore import QCoreApplication, QObject, QTimer, Signal
    from PySide6.QtNetwork import QNetworkReply
    from app.services.chat_explanations import ChatExplanations

    app = QCoreApplication.instance() or QCoreApplication([])
    key = Mock(return_value="")
    updates = []
    sent = []

    class FixtureReply(QObject):
        readyRead = Signal()
        finished = Signal()

        def __init__(self):
            super().__init__()
            self.status = 200
            self.data = b""
            self.setReadBufferSize = Mock()
            self.abort = Mock()  # A cancelled reply can still emit finished later.

        def bytesAvailable(self):
            return len(self.data)

        def readAll(self):
            return self.data

        def attribute(self, _name):
            return self.status

        def error(self):
            return QNetworkReply.NetworkError.NoError

    def post(request, body):
        # Intercept at Qt's network manager, before any request can leave the runner.
        assert request.url().scheme() == "https" and request.url().host() == "generativelanguage.googleapis.com"
        assert not request.url().hasQuery() and request.url().path().endswith(":generateContent")
        assert b"x-goog-api-key" in [bytes(h).lower() for h in request.rawHeaderList()]
        assert key.return_value.encode("ascii") not in bytes(body)
        reply = FixtureReply()
        sent.append((json.loads(bytes(body)), reply))
        return reply

    def finish(reply, answer="", status=200):
        parts = [{"thought": True, "text": "internal"}, {"text": answer}, {"text": "", "thoughtSignature": "signature"}]
        candidate = {"finishReason": "STOP", "content": {"role": "model", "parts": parts}}
        reply.status = status
        reply.data = json.dumps({"candidates": [candidate]}).encode()
        reply.readyRead.emit()
        reply.finished.emit()

    with patch("app.services.chat_explanations.QNetworkAccessManager") as network:
        network.return_value.post.side_effect = post
        service = ChatExplanations(key)
        service.updated.connect(updates.append)
        service.request("1", "open", "原文 A")
        assert not sent and updates[-1]["error"] and not updates[-1]["pending"]
        first = updates[-1]["turns"][0]["question"]
        assert "原文 A" in first and "日本語" in first
        key.return_value = "fixture-key-never-transmitted"
        service.request("1", "retry", "原文 A")
        first_body, reply_a = sent[-1]
        assert first_body["contents"] == [{"role": "user", "parts": [{"text": first}]}]
        assert "日本語" in first_body["systemInstruction"]["parts"][0]["text"]
        service.request("1", "open", "原文 A")
        service.request("1", "followup", "原文 A", "まだですか？")
        assert len(sent) == 1 and len(updates[-1]["turns"]) == 1 and updates[-1]["pending"]

        service.request("2", "open", "原文 B")
        body_b, reply_b = sent[-1]
        assert "原文 B" in body_b["contents"][0]["parts"][0]["text"] and len(body_b["contents"]) == 1
        finish(reply_b, "別の回答です。")
        finish(reply_a, "最初の回答です。")
        service.request("1", "open", "原文 A")
        assert len(sent) == 2 and updates[-1] == {
            "token": "1", "pending": False, "error": "", "turns": [{"question": first, "answer": "最初の回答です。"}]}

        service.request("1", "followup", "原文 A", "この表現の由来は？")
        follow_body, follow_reply = sent[-1]
        history = follow_body["contents"]
        assert [item["role"] for item in history] == ["user", "model", "user"]
        assert history[0] == first_body["contents"][0]
        assert history[1]["parts"] == [{"thought": True, "text": "internal"}, {"text": "最初の回答です。"},
                                       {"text": "", "thoughtSignature": "signature"}]
        assert "この表現の由来は？" in history[2]["parts"][0]["text"]
        assert "原文 B" not in json.dumps(history, ensure_ascii=False)
        finish(follow_reply, status=429)
        assert updates[-1]["error"] and len(updates[-1]["turns"]) == 2
        service.request("1", "open", "原文 A")
        assert len(sent) == 3 and updates[-1]["error"]
        service.request("1", "retry", "原文 A")
        assert len(sent) == 4 and sent[-1][0] == follow_body
        finish(sent[-1][1], "由来は不明です。")
        assert not updates[-1]["error"] and updates[-1]["turns"][-1]["answer"] == "由来は不明です。"
        service.request("2", "open", "原文 B")
        assert len(sent) == 4 and updates[-1]["turns"][0]["answer"] == "別の回答です。"

        service.request("1", "followup", "原文 A", "例文は？")
        late_reply = sent[-1][1]
        service.retain(set())
        late_reply.abort.assert_called_once()
        before = len(updates)
        finish(late_reply, "前の部屋の回答")
        assert len(updates) == before and not service.tokens()

        service.request("3", "open", "長すぎる回答")
        oversized = sent[-1][1]
        oversized.data = b"x" * oversized.setReadBufferSize.call_args.args[0]
        oversized.readyRead.emit()
        oversized.abort.assert_called_once()
        oversized.finished.emit()
        assert updates[-1]["error"] and not updates[-1]["pending"]

        service.request("3", "retry", "長すぎる回答")
        slow = sent[-1][1]
        slow.findChild(QTimer).timeout.emit()
        slow.abort.assert_called_once()
        slow.finished.emit()
        assert updates[-1]["error"] and not updates[-1]["pending"]
        service.close()
    del service, app


async def check_explanation(pages, preset, language):
    overlay, obs = pages["overlay"], pages["obs"]
    token, mirror = "999999999999999999999991", "999999999999999999999992"
    header = {"version": 1, "instanceId": "explanation-controls"}
    chat = {**header, "type": "chat", "pinToken": token, "data": {"text": "普通弹幕", "sequence": 1}}
    cross_room = {**header, "type": "chat-mirror", "pinToken": mirror, "data": {"text": "跨房弹幕", "sequence": 2}}
    frames = [{**header, "type": "ready", "online": True}, chat, cross_room]

    def button(value):
        return f'[data-dmj-explain-token="{value}"]'

    def card(value):
        return f'.dmj-explanation-card[data-dmj-explanation-token="{value}"]'

    async def host(page, name, detail):
        await page.evaluate(f"window.dispatchEvent(new CustomEvent({json.dumps(name)}, {{detail:{json.dumps(detail)}}}));")

    async def update(value, turns, *, pending=False, error=""):
        await host(overlay, "milky-explanation-from-host", {"token": value, "turns": turns, "pending": pending, "error": error})

    async def content(value, suffix=""):
        selector = json.dumps(card(value) + suffix)
        return await overlay.evaluate(f"document.querySelector({selector})?.textContent ?? null")

    for page in pages.values():
        await page.evaluate(f"""for (const frame of {json.dumps(frames)})
            window.dispatchEvent(new CustomEvent('dmj-frame', {{detail:{{...frame, serverTime:Date.now(), receivedAt:Date.now()}}}}));""")

    label = "解説" if language == "ja" else "解释"
    await overlay.evaluate(f"""(() => {{
        if (!window.dmjCanExplain) throw Error('Streamer-only controls unavailable');
        const prefix = 'milky-preset:explain:', original = console.debug, calls = [];
        window.explanationProbe = {{calls, restore:() => {{console.debug = original;}}}};
        console.debug = (...args) => {{
            if (String(args[0]).startsWith(prefix)) calls.push(JSON.parse(args[0].slice(prefix.length)));
            else original.apply(console, args);
        }};
        for (const token of {json.dumps([token, mirror])}) {{
            const b = document.querySelector('[data-dmj-explain-token="' + token + '"]');
            if (b?.textContent !== {json.dumps(label)} || !b.previousElementSibling?.matches('.dmj-pin-action'))
                throw Error('Missing explanation beside Pin: ' + token);
            b.click();
        }}
        if (calls.length || document.querySelector('.dmj-explanation-card')) throw Error('Untrusted click opened a card');
    }})()""")
    try:
        await overlay.click(button(token))
        ask = "この配信コメントはどういう意味ですか？"
        turn = {"question": ask, "answer": ""}
        await update(token, [turn], pending=True)
        assert await content(token, " .dmj-explanation-question") == ask
        await overlay.click(card(token) + " .dmj-explanation-close")
        turn["answer"] = "冗談です。<b>文字</b>"
        await update(token, [turn])
        assert await content(token) is None
        await overlay.click(button(token))
        # A cached result must be visible even before the host republishes the conversation.
        assert await content(token, " .dmj-explanation-answer") == turn["answer"]
        assert await overlay.evaluate(f"""(() => {{
            const panel = document.querySelector({json.dumps(card(token))});
            const title = panel.querySelector('.dmj-explanation-question');
            return !!panel.closest('[data-dmj-chat]') && title.lang === 'ja' && title.nextElementSibling?.tagName === 'HR'
                && title.nextElementSibling.nextElementSibling?.matches('.dmj-explanation-answer')
                && !panel.querySelector('.dmj-explanation-answer b');
        }})()""")

        follow = "他の使い方も教えてください。"
        await overlay.evaluate(f"""(() => {{
            const input = document.querySelector({json.dumps(card(token) + ' .dmj-explanation-input')});
            input.value = {json.dumps(follow)};
            input.dispatchEvent(new Event('input', {{bubbles:true}}));
        }})()""")
        await overlay.click(card(token) + " .dmj-explanation-send")
        second = {"question": follow, "answer": ""}
        await update(token, [turn, second], error="再試行してください。")
        await overlay.click(card(token) + " .dmj-explanation-retry")
        second["answer"] = "日本語の例文です。"
        await update(token, [turn, second])
        await overlay.click(button(token))
        assert await content(token) is None

        await overlay.click(button(mirror))
        await update(mirror, [{"question": "別の質問です。", "answer": "別のコメントの回答です。"}])
        assert await content(mirror, " .dmj-explanation-answer") == "別のコメントの回答です。"
        await overlay.click(card(mirror) + " .dmj-explanation-close")

        for page in pages.values():
            await host(page, "milky-pin-from-host", chat)
        await overlay.click(".dmj-fixed-label " + button(token))
        answers = await overlay.evaluate(f"""[...document.querySelectorAll(
            {json.dumps('.dmj-slot ' + card(token) + ' .dmj-explanation-answer')})].map(el => el.textContent)""")
        assert answers == [turn["answer"], second["answer"]]
        await host(obs, "milky-explanation-from-host", {"token": token, "turns": [turn], "pending": False, "error": ""})
        assert await obs.evaluate("""!window.dmjCanExplain && !!document.querySelector('.dmj-fixed-label')
            && !document.querySelector('.dmj-explain-action, .dmj-explanation-card')""")
        calls = await overlay.evaluate("explanationProbe.calls")
        expected = [{"token": token, "action": "open"}, {"token": token, "action": "open"},
                    {"token": token, "action": "followup", "question": follow}, {"token": token, "action": "retry"},
                    {"token": mirror, "action": "open"}, {"token": token, "action": "open"}]
        assert calls == expected, f"{preset}/{language}: unexpected card requests: {calls}"
    finally:
        await overlay.evaluate("explanationProbe.restore(); delete window.explanationProbe;")
        for page in pages.values():
            await host(page, "milky-pin-from-host", None)
            await page.evaluate("window.dispatchEvent(new Event('dmj-reset'));")
    print(f"{preset}/{language}: attached Gemini cards, follow-up, retry, pin and OBS isolation", flush=True)
