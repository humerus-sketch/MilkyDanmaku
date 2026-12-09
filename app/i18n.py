"""国际化（简体中文 / 日本語）。"""

from __future__ import annotations

from typing import Any

LANG_ZH = "zh"
LANG_JA = "ja"

# key: (简体中文, 日本語)
_STRINGS: dict[str, tuple[str, str]] = {
    # ---------------- 通用 ----------------
    "app.name": ("Milky弹幕姬", "Milky弾幕姫"),
    "app.tagline": ("DMJ 直播弹幕悬浮显示", "DMJ のライブコメントを常時表示"),
    "app.author": ("作者", "作者"),
    "btn.ok": ("确定", "OK"),
    "btn.cancel": ("取消", "キャンセル"),
    "btn.apply": ("应用", "適用"),
    "btn.close": ("关闭", "閉じる"),
    "btn.reset": ("恢复默认", "初期値に戻す"),
    "btn.browse": ("浏览…", "参照…"),
    "btn.test": ("测试", "テスト"),
    "btn.save": ("保存", "保存"),
    "btn.delete": ("删除", "削除"),
    "btn.rename": ("重命名", "名前変更"),
    "btn.add": ("新建", "新規"),
    "btn.clear": ("清空", "クリア"),
    "btn.refresh": ("重播预览", "プレビューを再生"),
    "btn.open_folder": ("打开配置目录", "設定フォルダを開く"),
    "yes": ("是", "はい"),
    "no": ("否", "いいえ"),
    "on": ("开启", "オン"),
    "off": ("关闭", "オフ"),
    "unknown": ("未知", "不明"),
    "none": ("无", "なし"),

    # ---------------- 托盘 / 菜单 ----------------
    "tray.show": ("显示弹幕窗", "コメント窓を表示"),
    "tray.hide": ("隐藏弹幕窗", "コメント窓を隠す"),
    "tray.settings": ("设置…", "設定…"),
    "tray.click_through": ("鼠标穿透模式", "マウス透過モード"),
    "tray.edit_mode": ("编辑模式（可拖动）", "編集モード（移動可）"),
    "tray.clear": ("清空弹幕", "コメントを消す"),
    "tray.reconnect": ("重新连接", "再接続"),
    "menu.dmj_reconnect": ("重新连接 DMJ", "DMJ に再接続"),
    "menu.dmj_disconnect": ("断开 DMJ", "DMJ から切断"),
    "tray.stream_hide": ("隐藏推流窗", "配信ウィンドウを隠す"),
    "tray.stream_show": ("显示推流窗", "配信ウィンドウを表示"),
    "tray.login": ("扫码登录（显示完整昵称）", "QR ログイン（完全なニックネーム）"),
    "tray.quit": ("退出", "終了"),
    "tray.tooltip": ("Milky弹幕姬 - 双击打开设置", "Milky弾幕姫 - ダブルクリックで設定"),

    # ---------------- 状态 ----------------
    "status.idle": ("未连接", "未接続"),
    "status.connecting": ("正在连接…", "接続中…"),
    "status.resolving": ("正在解析房间…", "ルームを解析中…"),
    "status.connected": ("已连接", "接続済み"),
    "status.reconnecting": ("连接断开，{sec} 秒后重连…", "切断されました。{sec} 秒後に再接続…"),
    "status.disconnected": ("已断开", "切断済み"),
    "status.dmj_stopped": ("DMJ 已断开", "DMJ は切断済み"),
    "status.dmj_connecting": ("正在连接 DMJ…", "DMJ に接続中…"),
    "status.dmj_waiting_ready": ("已连接 DMJ，正在等待服务确认…", "DMJ に接続済み。サーバーの応答を待っています…"),
    "status.dmj_online": ("DMJ 已连接，B 站上游在线", "DMJ に接続済み。Bilibili の上流はオンラインです"),
    "status.dmj_offline": ("DMJ 已连接，B 站上游离线", "DMJ に接続済み。Bilibili の上流はオフラインです"),
    "status.dmj_reconnecting": ("{seconds} 秒后重新连接 DMJ…", "{seconds} 秒後に DMJ に再接続します…"),
    "status.dmj_no_token": ("请填写 DMJ 接收令牌", "DMJ の受信用トークンを入力してください"),
    "status.dmj_auth_failed": ("DMJ 拒绝鉴权，请核对房间审批和接收令牌", "DMJ の認証に失敗しました。ルームの承認と受信用トークンを確認してください"),
    "status.dmj_connection_failed": ("连接 DMJ 失败", "DMJ に接続できませんでした"),
    "status.dmj_insecure_transport": ("此 DMJ 地址需要使用 WSS 或 HTTPS", "この DMJ アドレスには WSS または HTTPS が必要です"),
    "status.dmj_invalid_config": ("请检查 DMJ 地址和接收令牌格式", "DMJ の URL と受信用トークンの形式を確認してください"),
    "status.feed_connecting": ("正在连接外部事件流…", "外部イベントストリームに接続中…"),
    "status.feed_connected": ("外部事件流已连上", "外部イベントストリーム接続完了"),
    "status.feed_error": ("外部事件流：{message}", "外部イベントストリーム：{message}"),
    "status.feed_takeover": (
        "外部事件流接管弹幕源：只接收与展示，已停掉 B 站房间连接",
        "外部イベントストリームが引き継ぎました：受信と表示のみ、B 駅ルーム接続は停止",
    ),
    "status.feed_room_blocked": (
        "外部事件流正在推弹幕；要改连 B 站房间请先在设置里关掉「优先使用外部流」",
        "外部イベントストリームが配信中です。B 駅ルームに接続するには設定で「外部ストリームを優先」をオフにしてください",
    ),
    "status.feed_restored": (
        "外部事件流已恢复，自动切回",
        "外部イベントストリームが復旧し、自動で切り替えました",
    ),
    "status.feed_fallback": (
        "外部事件流断开，已自动切回本地采集并恢复本机翻译",
        "外部イベントストリームが切れたため、ローカル取得と本機翻訳に自動で戻りました",
    ),
    "status.feed_fallback_no_room": (
        "外部事件流连不上，但没填房间号，无法切本地采集——请在设置 → 连接里填上房间号",
        "外部ストリームに繋がりませんが、ルームIDが未設定のためローカル取得に切り替えられません。設定 → 接続 でルームIDを入力してください",
    ),
    "status.error": ("错误：{msg}", "エラー：{msg}"),
    "status.room": ("房间 {room}", "ルーム {room}"),
    "status.popularity": ("人气 {value}", "人気 {value}"),
    "status.watched": ("看过 {value}", "視聴 {value}"),
    "status.translating": ("翻译队列 {n}", "翻訳キュー {n}"),
    "status.offline": ("主播未开播", "配信はオフラインです"),
    "status.live": ("直播中", "配信中"),
    "status.passthrough_on": ("已进入穿透模式（按 {hotkey} 返回编辑）", "マウス透過モード（{hotkey} で編集に戻る）"),
    "status.passthrough_off": ("已进入编辑模式（可拖动 / 缩放）", "編集モード（移動・サイズ変更が可能）"),
    "status.drag_hint": (
        "拖窗口请按住顶部那一条（弹幕区只浏览不拖动）",
        "ウィンドウ移動は上部のバーをドラッグしてください",
    ),
    "status.cleared": ("已清空弹幕", "コメントを消去しました"),
    "status.backfill_truncated": ("回补范围已达上限，较早的弹幕可能缺失", "補完範囲の上限に達したため、古いコメントが一部欠けている可能性があります"),
    "status.stream_hidden": ("推流窗已隐藏，按 {hotkey} 可恢复", "配信ウィンドウを隠しました（{hotkey} で復帰）"),
    "status.stream_ghost": ("推流窗已隐身（本地看不见，OBS 采集照常），按 {hotkey} 恢复", "配信ウィンドウを透明にしました（ローカルではほぼ見えません／OBS の取り込みは継続）。{hotkey} で復帰"),
    "status.stream_cloaked": ("推流窗已隐藏（本地完全不可见，OBS 采集照常），按 {hotkey} 恢复", "配信ウィンドウを非表示にしました（ローカルでは完全に見えません／OBS の取り込みは継続）。{hotkey} で復帰"),
    "status.stream_cloaked_nokey": ("推流窗已隐藏（本地完全不可见，OBS 采集照常），可从托盘或右键菜单恢复", "配信ウィンドウを非表示にしました（ローカルでは完全に見えません／OBS の取り込みは継続）。トレイ／右クリックメニューで復帰"),
    "status.stream_ghost_nokey": ("推流窗已隐身（本地看不见，OBS 采集照常），可从托盘或右键菜单恢复", "配信ウィンドウを透明にしました（ローカルではほぼ見えません／OBS の取り込みは継続）。トレイ／右クリックメニューで復帰"),
    "status.stream_hidden_nokey": ("推流窗已隐藏，可从托盘或右键菜单恢复", "配信ウィンドウを隠しました（トレイ／右クリックメニューで復帰）"),
    "status.stream_shown": ("推流窗已显示", "配信ウィンドウを表示しました"),
    "status.stream_disabled": ("推流窗未开启（设置 → 外观）", "配信ウィンドウは無効です（設定 → 外観）"),
    "status.no_room": ("请先在设置中填写直播间房间号", "設定でルームIDを入力してください"),
    "status.reconnected": ("已重新连接", "再接続しました"),
    "status.guest": ("访客模式：昵称已被 B 站隐藏", "ゲストモード：ニックネームは非表示"),
    "status.guest_hint": (
        "未登录：B 站隐藏了观众昵称，可在托盘菜单扫码登录",
        "未ログイン：ニックネームが伏せられています。トレイメニューから QR ログインできます",
    ),
    "status.login_ok": ("登录成功，昵称已恢复正常", "ログインしました。ニックネームが表示されます"),
    "status.login_as": ("已登录：{name}", "ログイン済み：{name}"),
    "status.guest_still": (
        "Cookie 未能生效，B 站仍按访客返回打码昵称，请在托盘菜单重新扫码登录",
        "Cookie が反映されていません。トレイメニューから再ログインしてください",
    ),

    # ---------------- 扫码登录 ----------------
    "login.title": ("扫码登录 B 站", "B 駅に QR ログイン"),
    "login.why": (
        "未登录时 B 站会隐藏观众昵称（只显示首字 + ***）。扫码登录后即可看到完整昵称。",
        "未ログインの間、B 駅はニックネームを伏せます（頭文字＋***）。QR ログインで完全な名前が表示されます。",
    ),
    "login.waiting": ("请用 B 站手机客户端扫码", "B 駅スマホアプリでスキャンしてください"),
    "login.waiting_tv": (
        "请用 B 站手机客户端扫码，并在手机上点「确认登录」",
        "B 駅スマホアプリでスキャンし、スマホで「ログインを承認」を押してください",
    ),
    "login.scanned": ("已扫码，请在手机上确认登录", "スキャン済み。スマホで承認してください"),
    "login.success": ("登录成功", "ログイン成功"),
    "login.success_as": ("登录成功：{name}", "ログイン成功：{name}"),
    "login.verifying": ("已确认，正在校验登录状态…", "承認済み。ログイン状態を確認中…"),
    "login.countdown": ("二维码 {sec} 秒后自动刷新", "QR は {sec} 秒後に自動更新されます"),
    "login.refreshed": (
        "二维码已过期，已自动换新，请用手机重新扫码",
        "QR の期限切れ。新しい QR を表示しました。もう一度スキャンしてください",
    ),
    "login.verify_failed": (
        "登录态校验未通过，已换新二维码，请重新扫码",
        "ログイン確認に失敗しました。新しい QR で再度スキャンしてください",
    ),
    "login.expired": ("二维码已失效，点「刷新二维码」重试", "QR の有効期限切れ。「QR を更新」を押してください"),
    "login.refresh": ("刷新二维码", "QR を更新"),
    "login.error": ("二维码获取失败，请检查网络后重试", "QR の取得に失敗しました。通信を確認してください"),
    "login.no_qr_lib": ("缺少二维码组件，无法显示二维码", "QR コンポーネントが無く表示できません"),

    # ---------------- 设置窗口 ----------------
    "settings.title": ("设置", "設定"),
    "settings.search": ("搜索设置项，比如「气泡」「快捷键」", "設定を検索（例：吹き出し・ショートカット）"),
    "tab.language": ("语言", "言語"),
    "ui.language_hint": ("立即切换设置、主播窗口和 OBS 预设的界面语言。弹幕原文和译文仍按消息显示。",
                         "設定・配信者用・OBS 用の表示言語をすぐに切り替えます。コメントの原文と翻訳は受信した内容のままです。"),
    "google_ai.tab": ("弹幕解释", "コメント解説"),
    "google_ai.key": ("Google AI API 密钥", "Google AI API キー"),
    "google_ai.hint": ("点击弹幕的「解释」时，客户端会用此密钥向 Gemini 提问。密钥保存在当前用户的系统凭据库中。",
                       "コメントの「解説」を押すと、このキーで Gemini に質問します。キーは現在のユーザーのシステム資格情報ストアに保存されます。"),
    "google_ai.enter": ("粘贴 API 密钥", "API キーを貼り付け"),
    "google_ai.replace": ("输入新密钥可替换已保存的密钥", "保存済みのキーを変更するには、新しいキーを入力"),
    "google_ai.saved": ("已保存密钥", "キーを保存済み"),
    "google_ai.missing": ("尚未设置密钥", "キーは未設定です"),
    "google_ai.unavailable": ("暂时无法读取系统凭据库。", "システムの資格情報ストアを読み取れません。"),
    "google_ai.remove": ("应用时移除已保存的密钥", "適用時に保存済みのキーを削除"),
    "google_ai.invalid": ("请粘贴完整的 API 密钥，并检查是否含有空格或换行。", "API キー全体を貼り付け、空白や改行が含まれていないことを確認してください。"),
    "google_ai.save_failed": ("无法更新系统凭据库。请检查当前用户的凭据库是否可用，然后重试。",
                              "システムの資格情報ストアを更新できませんでした。現在のユーザーがストアにアクセスできることを確認し、再試行してください。"),
    "tab.connection": ("连接", "接続"),
    "page.presets": ("页面预设", "ページプリセット"),
    "page.active": ("显示页面", "表示ページ"),
    "page.motion": ("当前预设的事件动效", "このプリセットのイベント演出"),
    "page.motion.standard": ("标准", "標準"),
    "page.motion.light": ("轻量（仅卡片）", "軽量（カードのみ）"),
    "page.motion.off": ("关闭", "オフ"),
    "page.zoom": ("页面缩放", "ページの拡大率"),
    "page.import_section": ("导入自定义页面", "カスタムページの読み込み"),
    "page.import_hint": (
        "选择 ZIP 文件。根目录放 manifest.json，entry 指向包内 HTML。CSS、JS、图片用相对路径引用。"
        "可先保存示例 ZIP，解压修改页面和清单 ID，再把目录里的文件压成 ZIP。包内附中日文说明。",
        "ZIP の直下に manifest.json を置き、entry に ZIP 内の HTML を指定します。素材は相対パスで参照します。"
        "サンプルを保存して展開し、ページと ID を編集して中身を再び ZIP にしてください。日中両言語の手順を同梱しています。"),
    "page.export_example": ("保存可修改的示例 ZIP…", "編集用サンプル ZIP を保存…"),
    "page.export_failed": ("无法保存示例 ZIP。{error}", "サンプル ZIP を保存できませんでした。{error}"),
    "page.error.path_long": ("页面资源路径过长", "リソースのパスが長すぎます"),
    "page.error.path": ("页面资源路径无效", "リソースの相対パスが無効です"),
    "page.error.manifest_file": ("页面清单必须是本地普通文件", "manifest.json には通常のファイルを指定してください"),
    "page.error.manifest_size": ("页面清单太大", "manifest.json は 64 KiB 以内にしてください"),
    "page.error.manifest_json": ("页面清单需要有效的 UTF-8 JSON 对象", "manifest.json には有効な UTF-8 の JSON オブジェクトが必要です"),
    "page.error.schema": ("不支持的页面预设格式", "対応していないプリセット形式です"),
    "page.error.id": ("页面预设 ID 无效", "プリセット ID が無効です"),
    "page.error.name": ("页面预设名称无效", "プリセット名が無効です"),
    "page.error.entry": ("页面预设缺少 HTML 入口", "HTML の入口が指定されていません"),
    "page.error.entry_link": ("页面入口不可经过链接", "HTML の入口にはリンクを経由しないパスを指定してください"),
    "page.error.entry_html": ("页面预设需要本地 HTML 入口", "指定した HTML ファイルが ZIP 内に見つかりません"),
    "page.error.limits": ("页面包超出文件数或大小限制", "ZIP のファイル数または展開後のサイズが上限を超えています"),
    "page.error.filename": ("页面包文件名无效", "ZIP 内のファイル名が無効です"),
    "page.error.special": ("页面包包含加密文件、链接或特殊文件", "暗号化されたファイル、リンク、特殊ファイルは読み込めません"),
    "page.error.conflict": ("页面包包含同名资源或文件与目录冲突", "重複する名前またはファイル名とフォルダー名の衝突があります"),
    "page.error.zip_size": ("页面 ZIP 超出大小限制", "ZIP ファイルがサイズ制限を超えています"),
    "page.error.dir_link": ("页面预设目录不能是链接", "プリセットの保存先にはリンクを使用できません"),
    "page.error.zip_read": ("无法读取页面 ZIP", "プリセットの ZIP を読み込めません"),
    "page.error.manifest_root": ("ZIP 根目录缺少 manifest.json。请压缩文件夹内的文件，不要再套一层目录。", "ZIP の直下に manifest.json がありません。外側のフォルダーではなく、中のファイルを圧縮してください。"),
    "page.error.duplicate_id": ("已存在预设 ID「{id}」。请在 manifest.json 中更换 ID 后重新导入。", "プリセット ID「{id}」は使用中です。manifest.json の ID を変更してから読み込んでください。"),
    "page.import": ("导入页面预设…", "ページプリセットを読み込む…"),
    "page.not_found": ("未找到所选页面，请在设置中选择或导入预设。", "ページが見つかりません。設定でプリセットを選択または読み込んでください。"),
    "page.explain_unavailable": ("这条弹幕已移除或没有可解释的文字。", "このコメントは削除されたか、解説できる本文がありません。"),
    "page.loading": ("正在加载页面…", "ページを読み込み中…"),
    "page.load_failed": ("页面加载失败，请检查预设文件。", "ページの読み込みに失敗しました。プリセットを確認してください。"),
    "tab.appearance": ("外观", "外観"),
    "tab.window": ("窗口", "ウィンドウ"),
    "tab.translation": ("翻译", "翻訳"),
    "tab.glossary": ("术语库", "用語集"),
    "tab.filter": ("过滤", "フィルタ"),
    "tab.hotkey": ("快捷键", "ホットキー"),
    "tab.profile": ("配置方案", "プロファイル"),
    "tab.about": ("关于", "情報"),

    # 术语库
    "gloss.enabled": ("启用术语库（自定义固定译法）", "用語集を有効化（固定訳）"),
    "gloss.hint": (
        "在原文里出现指定词时，模型会优先按你给的译法输出。只有命中的条目才会发给模型，"
        "不会拖慢翻译。适用于本地模型、Ollama、OpenAI、DeepSeek 这类接受提示词的引擎。",
        "原文に指定の語が出たとき、その訳語を優先させます。ヒットした項目だけを送るため"
        "速度への影響はほぼありません。ローカルモデル・Ollama・OpenAI・DeepSeek など"
        "プロンプトを渡せるエンジンで有効です。",
    ),
    "gloss.col_source": ("原文", "原語"),
    "gloss.col_target": ("指定译法", "訳語"),
    "gloss.col_dir": ("方向", "方向"),
    "gloss.col_note": ("备注", "メモ"),
    "gloss.col_enabled": ("启用", "有効"),
    "gloss.add": ("添加", "追加"),
    "gloss.remove": ("删除选中", "選択を削除"),
    "gloss.builtin": ("载入内置术语", "内蔵用語を読み込む"),
    "gloss.import": ("导入…", "インポート…"),
    "gloss.export": ("导出…", "エクスポート…"),
    "gloss.count": ("共 {total} 条，启用 {active} 条", "全 {total} 件・有効 {active} 件"),
    "gloss.types_hint": (
        "导入格式：每行「原文<Tab>译文[<Tab>方向[<Tab>备注]]」，方向写成 zh>ja 这种形式。"
        "原文或译文留空的行不会保存。",
        "インポート形式：1 行につき「原語<Tab>訳語[<Tab>方向[<Tab>メモ]]」。"
        "方向は zh>ja のように指定します。原語か訳語が空の行は保存されません。",
    ),
    "gloss.import_failed": ("导入失败：{msg}", "インポートに失敗しました：{msg}"),
    "gloss.imported": ("已导入 {count} 条", "{count} 件をインポートしました"),
    "gloss.exported": ("已导出 {count} 条", "{count} 件を書き出しました"),
    "gloss.builtin_done": ("内置术语已在列表里", "内蔵用語は既に一覧にあります"),
    "gloss.dir_any": ("通用", "共通"),
    "gloss.dir_zh_ja": ("中→日", "中→日"),
    "gloss.dir_ja_zh": ("日→中", "日→中"),
    "gloss.dir_zh_en": ("中→英", "中→英"),
    "gloss.dir_en_zh": ("英→中", "英→中"),
    "gloss.dir_ja_en": ("日→英", "日→英"),
    "gloss.dir_en_ja": ("英→日", "英→日"),

    # 连接
    "conn.room_id": ("直播间房间号", "ルームID"),
    "conn.room_placeholder": ("房间号 / 直播间链接", "ルームID / 配信URL"),
    "conn.room_hint": (
        "支持短号、真实房间号，或直接粘贴直播间链接（如 6 / 21452505 / https://live.bilibili.com/6）",
        "短いID・実ID・配信URL（例：6 / 21452505 / https://live.bilibili.com/6）に対応",
    ),
    "conn.only_this_room": ("只显示本房间消息", "このルームのコメントのみ表示"),
    "conn.only_this_room_hint": (
        "过滤掉 B 站推送的其他直播间广告/跳转广播，避免串台",
        "他ルームへの広告・ジャンプ告知を除外し、別配信の混入を防ぎます",
    ),
    "err.room_not_exist": (
        "房间不存在（60004）：请检查房间号是否为该主播的直播间号",
        "ルームが存在しません（60004）：ルームIDをご確認ください",
    ),
    "err.risk": (
        "被 B 站风控拦截：请在设置里填写 Cookie 后重试",
        "Bilibili の規制でブロックされました：設定で Cookie を入力してください",
    ),
    "err.banned": ("该直播间当前不可用（已封禁或未开播）", "このルームは現在利用できません（BAN または未配信）"),
    "err.network": ("网络请求失败：{msg}", "通信に失敗しました：{msg}"),
    "conn.bad_room": ("请输入有效的房间号（纯数字或直播间链接）", "有効なルームIDを入力してください"),
    "conn.auto_connect": ("启动时自动连接", "起動時に自動接続"),
    "conn.auto_reconnect": ("断线自动重连", "切断時に自動再接続"),
    "conn.max_delay": ("最大重连间隔（秒）", "再接続の最大間隔（秒）"),
    "conn.cookie": ("Cookie（可选，提升稳定性）", "Cookie（任意・安定性向上）"),
    "conn.cookie_hint": ("可粘贴浏览器中的 SESSDATA=buvid3=… 等内容", "ブラウザの SESSDATA=… などを貼り付け可能"),
    "conn.login": ("扫码登录", "QR ログイン"),
    "conn.login_hint": (
        "未登录时 B 站会把所有观众昵称显示成「开***」，扫码登录后恢复正常",
        "未ログインだと B 駅はニックネームを「開***」のように伏せます。QR ログインで戻ります",
    ),
    "conn.test": ("连接测试", "接続テスト"),
    "conn.testing": ("测试中…", "テスト中…"),
    "conn.test_ok": ("连接成功：房间 {room}（{title}）", "接続成功：ルーム {room}（{title}）"),
    "conn.test_fail": ("连接失败：{msg}", "接続失敗：{msg}"),

    # 外部事件流（联调）
    "conn.feed_section": ("外部事件流（WebSocket）", "外部イベントストリーム（WebSocket）"),
    "conn.feed_enabled": ("启用外部事件流", "外部イベントストリームを有効にする"),
    "conn.feed_hint": (
        "对端服务器直接往这条 wss 推事件。在线时本机只负责接收与展示，"
        "不再自己采集、也不再调本地翻译（对端推了译文就直接用）。",
        "相手サーバーがこの wss にイベントを直接プッシュします。接続中は本機は受信と表示だけを行い、"
        "ローカル取得や翻訳は行いません（訳文が届いていればそのまま表示します）。",
    ),
    "conn.feed_exclusive": ("优先使用外部流（不再同时连 B 站房间）", "外部ストリームを優先（B 駅ルームと同時接続しない）"),
    "conn.feed_exclusive_hint": (
        "对端推的已经是全量事件，再同时连 B 站房间会让同一条弹幕出现两遍。",
        "相手が全イベントを送ってくるため、B 駅ルームにも同時接続すると同じ弾幕が二重に表示されます。",
    ),
    "conn.feed_autofallback": ("外部流连不上时自动切本地采集", "外部ストリーム不通ならローカル取得に切替"),
    "conn.feed_autofallback_hint": (
        "断开超过下面这个秒数还没回来，就自动连 B 站房间顶上，并恢复本机翻译；"
        "外部流恢复后自动切回去，不会两路同时上屏。",
        "下の秒数以上つながらない場合、B 駅ルームに自動接続し、本機翻訳も再開します。"
        "復旧すれば自動で戻り、二重表示にはなりません。",
    ),
    "conn.feed_fallback_seconds": ("判定秒数", "切替までの秒数"),
    "conn.feed_url": ("地址", "URL"),
    "conn.feed_token": ("Token", "トークン"),
    "conn.feed_auth": ("鉴权方式", "認証方法"),
    "conn.feed_header": ("头部名称", "ヘッダー名"),
    "conn.feed_test": ("测试连接", "接続テスト"),
    "binding.section": ("主播房间申请", "配信ルームの利用申請"),
    "binding.anchor": ("主播身份码", "配信者の認証コード"),
    "binding.submit": ("提交申请", "申請する"),
    "binding.resume": ("查询已有申请并连接", "保存済みの申請を確認して接続"),
    "binding.status": ("申请状态", "申請状況"),
    "binding.manual": ("手动接收令牌", "受信用トークンで接続"),
    "binding.plaintext": ("当前地址使用 HTTP / WS，身份码和令牌会在网络中明文传输。", "現在の URL は HTTP / WS です。認証コードとトークンはネットワーク上を平文で送信されます。"),
    "binding.hint": ("管理员批准且接收令牌就绪后，客户端会自动连接。", "管理者の承認後、受信用トークンの準備が整うと自動で接続します。"),
    "binding.idle": ("输入房间号和主播身份码提交申请；已有申请可在原电脑上查询。", "ルーム ID と配信者の認証コードを入力して申請してください。申請済みの場合は、申請したパソコンで状況を確認できます。"),
    "binding.submitting": ("正在提交申请…", "申請を送信しています…"),
    "binding.checking": ("正在查询申请…", "申請状況を確認しています…"),
    "binding.pending": ("等待管理员批准，客户端会自动查询。", "管理者の承認待ちです。状況は自動で更新されます。"),
    "binding.waiting": ("已批准，正在等待房间配置和接收令牌。", "承認されました。ルーム設定と受信用トークンの準備を待っています。"),
    "binding.ready": ("已获批并取得接收令牌。", "承認され、受信用トークンを取得しました。"),
    "binding.revoked": ("申请已拒绝或撤销。确认房间授权后可重新提交。", "申請は却下または取り消されました。利用許可を確認後、再申請できます。"),
    "binding.error": ("本次操作未完成，请查询已有申请。", "操作を完了できませんでした。保存済みの申請をご確認ください。"),
    "binding.storage": ("无法访问本机的申请凭据，请检查当前用户的数据目录与权限。", "このパソコンに保存された申請の認証情報にアクセスできません。ユーザーのデータフォルダーとアクセス権を確認してください。"),
    "binding.ambiguous": ("本房间有多份已保存申请，请向管理员核对申请 ID。", "保存済みの申請が複数あります。申請 ID を管理者にご確認ください。"),
    "binding.not_found": ("找不到此房间的申请，请核对 DMJ 地址和房间号。", "このルームの申請が見つかりません。DMJ URL とルーム ID を確認してください。"),
    "binding.unauthorized": ("申请凭据已失效，请与管理员核对申请。", "申請の認証情報が無効です。管理者に申請状況をご確認ください。"),
    "binding.rate_limited": ("服务请求次数已达上限，请稍后再试。", "リクエストの上限に達しました。しばらくしてからお試しください。"),
    "binding.network": ("暂时无法联系 DMJ，请检查网络及服务地址。", "DMJ に接続できません。ネットワークとサーバーの URL を確認してください。"),
    "binding.unavailable": ("申请服务暂不可用，请稍后再查询。", "現在、申請サービスを利用できません。しばらくしてから再度ご確認ください。"),
    "binding.protocol": ("申请接口返回了无法识别的数据，请核对服务器版本。", "申請 API の応答を読み取れません。サーバーのバージョンをご確認ください。"),
    "binding.submission_unknown": ("未收到有效的提交结果。请先让管理员核对该房间已有申请，再决定是否重新提交。", "申請の送信結果を確認できません。再送する前に、このルームの申請状況を管理者にご確認ください。"),
    "binding.busy": ("正在处理上一次请求，请稍候。", "前のリクエストを処理しています。少々お待ちください。"),
    "binding.invalid_url": ("请填写有效的 DMJ 地址。", "有効な DMJ URL を入力してください。"),
    "binding.invalid_room": ("请填写有效的正式直播间房号。", "正式な配信ルームの ID を入力してください。"),
    "binding.invalid_anchor": ("请填写有效的主播身份码。", "有効な配信者の認証コードを入力してください。"),
    "binding.room_status": ("房间 {room} · {status}", "ルーム {room} · {status}"),
    "binding.application_id": ("申请 ID　{id}", "申請 ID　{id}"),
    "conn.dmj_section": ("DMJ 连接", "DMJ 接続"),
    "conn.dmj_url": ("DMJ 地址", "DMJ URL"),
    "conn.dmj_token": ("接收令牌", "受信用トークン"),
    "conn.dmj_status": ("当前连接", "現在の接続"),
    "conn.dmj_save_connect": ("保存并连接", "保存して接続"),
    "conn.dmj_unsaved": ("手动连接的修改尚未保存。点击“保存并连接”后生效。", "手動接続の変更は未保存です。「保存して接続」で反映されます。"),
    "conn.dmj_save_failed": ("无法保存 DMJ 连接设置", "DMJ の接続設定を保存できませんでした"),
    "conn.dmj_probe_online": ("测试通过，DMJ 已确认 B 站上游在线", "テスト成功。DMJ は Bilibili の上流がオンラインと確認しました"),
    "conn.dmj_probe_offline": ("测试通过，DMJ 已确认 B 站上游离线", "テスト成功。DMJ は Bilibili の上流がオフラインと確認しました"),
    "conn.dmj_probe_timeout": ("等待 DMJ 确认连接超时", "DMJ の接続確認がタイムアウトしました"),
    "conn.dmj_probe_rate_limited": ("DMJ 连接数已达上限，稍后再试", "DMJ の接続数が上限に達しました。後でもう一度お試しください"),
    "conn.dmj_probe_invalid_protocol": ("未收到有效的 DMJ v1 响应，请检查地址", "有効な DMJ v1 応答がありません。URL を確認してください"),
    "conn.feed_testing": ("正在试连…", "接続を試しています…"),
    "conn.feed_no_url": ("请先填写地址", "先に URL を入力してください"),
    "conn.feed_schema_ok": (
        "字段对照表：{name}（严格映射）",
        "フィールド対応表：{name}（厳密マッピング）",
    ),
    "conn.feed_schema_none": (
        "未找到字段对照表，按字段名猜测解析",
        "フィールド対応表が見つかりません。フィールド名から推測します",
    ),
    "conn.feed_schema_bad": (
        "对照表有问题：{msg}",
        "対応表に問題があります：{msg}",
    ),
    "conn.feed_hint2": (
        "「测试连接」只连 5 秒，收到帧就把首帧摘出来给你看；401 说明 Token 或鉴权方式不对。\n"
        "对端给了字段对照表，就存成 userdata/feed_schema.json，程序会自动改用精确映射（不再猜字段名）。",
        "「接続テスト」は 5 秒だけ接続し、受信したら最初のフレームを表示します。401 はトークンか認証方法の誤りです。\n"
        "相手からフィールド対応表をもらったら userdata/feed_schema.json に保存すると、自動で厳密マッピングに切り替わります。",
    ),
    "feed.auth.auto": ("自动（逐个试，推荐）", "自動（順に試す・推奨）"),
    "feed.auth.bearer": ("Bearer 头", "Bearer ヘッダー"),
    "feed.auth.header": ("自定义头（填下面的名称）", "カスタムヘッダー（下の名前を入力）"),
    "feed.auth.query": ("URL 参数", "URL パラメータ"),
    "feed.auth.first_frame": ("首帧鉴权", "初回フレームで認証"),
    "feed.auth.none": ("不鉴权", "認証なし"),

    # 外观
    "appr.font": ("字体", "フォント"),
    "appr.font_size": ("字号", "文字サイズ"),
    "appr.name_scale": ("用户名大小（%）", "ユーザー名サイズ（%）"),
    "appr.trans_scale": ("译文大小（%）", "翻訳サイズ（%）"),
    "appr.avatar_size": ("头像大小", "アイコンサイズ"),
    "appr.show_avatar": ("显示头像", "アイコンを表示"),
    "appr.show_username": ("显示用户名", "ユーザー名を表示"),
    "appr.show_time": ("显示发送时间", "送信時刻を表示"),
    "appr.show_medal": ("显示粉丝勋章", "ファンメダルを表示"),
    "appr.show_user_level": ("显示用户等级", "ユーザーレベルを表示"),
    "appr.medal_scale": ("勋章大小（%）", "メダルサイズ（%）"),
    "appr.medal_color": ("粉丝牌颜色（固定）", "ファンメダル色（固定）"),
    "appr.guard_effect": ("大航海牌特效（流光）", "大航海メダル演出（光沢）"),
    "appr.show_emotes": ("显示弹幕表情", "コメントの絵文字を表示"),
    "appr.colors": ("颜色", "色"),
    "appr.text_color": ("正文颜色", "本文の色"),
    "appr.name_color": ("用户名颜色", "ユーザー名の色"),
    "appr.trans_color": ("译文颜色", "翻訳の色"),
    "appr.gift_color": ("礼物颜色", "ギフトの色"),
    "appr.sc_color": ("醒目留言颜色", "スーパーチャットの色"),
    "appr.guard_color": ("舰长颜色", "艦長の色"),
    "appr.outline": ("描边", "縁取り"),
    "appr.outline_enabled": ("启用文字描边", "文字の縁取りを有効化"),
    "appr.outline_color": ("描边颜色", "縁取りの色"),
    "appr.outline_width": ("描边宽度", "縁取りの太さ"),
    "appr.shadow": ("阴影", "影"),
    "appr.shadow_enabled": ("启用文字阴影", "文字の影を有効化"),
    "appr.shadow_offset": ("阴影偏移", "影のオフセット"),
    "appr.shadow_alpha": ("阴影浓度", "影の濃さ"),
    "appr.bg": ("背景", "背景"),
    "appr.bg_enabled": ("显示条目背景", "行の背景を表示"),
    "appr.bg_color": ("背景颜色", "背景色"),
    "appr.paid_entry_effect": ("礼物、SC 和上舰入场动效", "ギフト・SC・大航海の登場演出"),
    "appr.paid_bg_opacity": (
        "付费条目不透明度（礼物 / SC / 上舰）",
        "課金項目の不透明度（ギフト / SC / 入艦）",
    ),
    "appr.paid_style": ("付费条目款式（礼物 / SC / 上舰）", "課金項目のスタイル（ギフト / SC / 入艦）"),
    "paid_style.glow": ("色晕渐变", "グラデーション"),
    "paid_style.card": ("原生色卡", "カラーカード"),
    "paid_style.glass": ("玻璃卡片", "ガラスカード"),
    "paid_style.bar": ("极简侧带", "シンプルバー"),
    "paid_style.classic": ("经典款（平底＋左侧细条）", "クラシック（帯＋細いバー）"),
    "appr.bg_opacity": ("背景不透明度", "背景の不透明度"),
    "appr.radius": ("圆角", "角の丸み"),
    "appr.bubble_section": ("弹幕气泡", "コメントの吹き出し"),
    "appr.bubble": ("显示气泡", "吹き出しを表示"),
    "appr.bubble_style": ("气泡款式", "吹き出しのデザイン"),
    "appr.pixel_font": ("像素字体（点阵字）", "ピクセルフォント（ドット字）"),
    "appr.pixel_font_hint": (
        "开启后正文、名字、译文统一换成内置点阵字，字号自动对齐 12 的倍数（22 → 24），并关闭文字抗锯齿；配像素气泡最搭。",
        "オンにすると本文・名前・訳文を内蔵ドット字に統一。サイズは 12px 単位に丸め（22 → 24）、アンチエイリアスも切ります。ピクセル吹き出しとの相性が良いです。",
    ),
    "bubble_style.px_frame": ("像素 · 双框（白底黑字，四角方块）", "ピクセル・二重枠（白地に黒字）"),
    "bubble_style.px_dotted": ("像素 · 点线（白底黑字，点状边框）", "ピクセル・点線枠（白地に黒字）"),
    "bubble_style.px_capsule": ("像素 · 胶囊（白底黑字，圆角双线）", "ピクセル・カプセル（白地に黒字）"),
    "bubble_style.px_title": ("像素 · 标题栏（顶部灰条＋白底）", "ピクセル・タイトルバー（上部グレー帯）"),
    "bubble_style.px_dark": ("像素 · 暗框（黑底白字，阶梯尾）", "ピクセル・暗枠（黒地に白字）"),
    "bubble_style.px_tag": ("像素 · 标签（黑底＋左上小标签）", "ピクセル・タグ（黒地＋小タグ）"),
    "bubble_style.px_blue": ("像素 · 蓝框（深蓝底淡蓝字）", "ピクセル・青枠（紺地に淡青字）"),
    "bubble_style.px_blue_tag": ("像素 · 蓝标签（深蓝底＋小标签）", "ピクセル・青タグ（紺地＋小タグ）"),
    "bubble_style.tuck": ("贴肩（小圆角，角被头像含住）", "寄り肩（小さな丸角）"),
    "bubble_style.swoosh": ("柔和圆角", "ソフトな丸角"),
    "bubble_style.neko": ("猫耳（弧形尾＋耳朵）", "ねこみみ（カーブしっぽ＋耳）"),
    "bubble_style.sticker": ("贴纸（白描边）", "ステッカー（白フチ）"),
    "appr.bubble_color": ("气泡颜色（普通）", "吹き出しの色（通常）"),
    "appr.bubble_color_captain": ("气泡颜色 · 舰长", "吹き出しの色・艦長"),
    "appr.bubble_color_admiral": ("气泡颜色 · 提督", "吹き出しの色・提督"),
    "appr.bubble_color_governor": ("气泡颜色 · 总督", "吹き出しの色・総督"),
    "appr.bubble_opacity": ("气泡不透明度", "吹き出しの不透明度"),
    "appr.bubble_radius": ("气泡圆角", "吹き出しの角の丸み"),
    "appr.bubble_tail": ("气泡小尾巴", "吹き出しのしっぽ"),
    "appr.padding": ("内边距", "余白"),
    "appr.spacing": ("弹幕间距", "コメント間隔"),
    "appr.line_spacing": ("行距", "行間"),
    "appr.margin": ("窗口边距", "ウィンドウ余白"),
    "appr.max_items": ("最大显示条数", "最大表示件数"),
    "appr.scroll_speed": ("滚动速度（像素/秒）", "スクロール速度（px/秒）"),
    "appr.animate": ("启用滚动动画", "スクロールアニメーション"),
    "appr.fade_top": ("顶部渐隐", "上部をフェード"),
    "appr.wheel_history": ("滚轮翻看历史弹幕", "ホイールで過去コメントを遡る"),
    "appr.align_right": ("右对齐", "右寄せ"),

    # 窗口
    "win.opacity": ("窗口不透明度", "ウィンドウの不透明度"),
    "win.always_on_top": ("窗口置顶", "常に最前面"),
    "win.click_through": ("鼠标穿透（不遮挡直播操作）", "マウス透過（配信操作を妨げない）"),
    "win.drag_bar": ("顶部拖动条（只在顶上这条移动窗口）", "上部ドラッグバー（最上部だけで移動）"),
    "win.drag_bar_hint": (
        "拖动条上有六个小点，按住那条就能移动窗口；弹幕区域只浏览，不会误拖。关掉后整窗任意位置都能拖。",
        "バー右側の六つの点が目印です。そこを押したまま動かすとウィンドウが移動し、弾幕部分は誤って動きません。オフにするとどこでもドラッグできます。",
    ),
    "win.taskbar": ("在任务栏显示", "タスクバーに表示"),
    "win.stream_title": ("推流窗口（给 OBS 采集用）", "配信ウィンドウ（OBS キャプチャ用）"),
    "win.stream_window": ("开启推流窗口（给 OBS 做窗口采集）", "配信ウィンドウを開く（OBS のウィンドウキャプチャ用）"),
    "win.stream_scene": ("显示预设场景背景", "プリセットのシーン背景を表示"),
    "win.stream_bg": ("纯色模式底色", "単色モードの背景色"),
    "win.stream_hide_mode": ("隐藏推流窗时", "配信ウィンドウを隠すとき"),
    "stream_hide.cloak": (
        "系统隐藏：本地完全不可见，采集不中断",
        "システム非表示：ローカルでは完全に見えない／取り込みは継続",
    ),
    "stream_hide.ghost": (
        "近透明：留 1% 不透明度（浅色背景能看出一点）",
        "ほぼ透明：不透明度 1%（明るい背景ではうっすら見えます）",
    ),
    "stream_hide.close": (
        "彻底关闭：OBS 会停在最后一帧",
        "完全に閉じる：OBS は最後のフレームで止まります",
    ),
    "win.stream_hint": (
        "在 OBS 添加「窗口采集」，选择标题带「推流窗口」的窗口。"
        "内置预设的场景背景在等待弹幕时也会显示。要叠在游戏画面上，可以关闭场景背景，"
        "选择纯色模式底色，再用 OBS 的「色度键」抠掉该颜色。"
        "直播中想把它临时收起来，按 F8 或在窗口上右键选「隐藏推流窗」——不用关这个开关，"
        "OBS 的采集源也不受影响，再按一次 F8 就回来。"
        "隐藏时默认用系统级隐藏：屏幕上完全不出现（截图、录屏里也没有它），"
        "但窗口仍在持续重绘，OBS 里画面照常更新；下面那项可以改成「近透明」或「彻底关闭」。"
        "如果 OBS 里反而变成黑屏或冻住，把窗口采集的方法在「BitBlt」和"
        "「Windows 10 (1903 and up)」之间换一下再试——系统隐藏的窗口用 BitBlt 最稳。",
        "OBS の「ウィンドウキャプチャ」でタイトルに「配信ウィンドウ」が付く窓を選びます。"
        "内蔵プリセットのシーン背景はコメントを待っている間も表示されます。ゲーム映像に重ねるには、"
        "シーン背景をオフにし、単色モードの背景色を選んで OBS の「クロマキー」で抜いてください。"
        "配信中に一時的に隠したいときは F8、または右クリックで「配信ウィンドウを隠す」。"
        "このスイッチを切る必要はなく、OBS の取り込み元にも影響しません。もう一度 F8 で復帰します。"
        "隠すときは既定で「システム非表示」を使います：画面にはまったく出ません（スクショ・録画にも映りません）が、"
        "ウィンドウは描画を続けるので OBS 側の映像は更新され続けます。次の項目で「ほぼ透明」「完全に閉じる」も選べます。"
        "OBS 側が黒くなる／止まる場合は、取り込み方法を「BitBlt」と「Windows 10 (1903 and up)」で"
        "入れ替えてお試しください（システム非表示のウィンドウは BitBlt が最も安定します）。",
    ),
    "stream.name": ("推流窗口", "配信ウィンドウ"),
    "stream.hint_obs": ("OBS 窗口采集用 · 可临时隐藏", "OBS 取り込み用・一時的に隠せます"),
    "stream.hide_menu": ("隐藏推流窗（{hotkey} 恢复）", "配信ウィンドウを隠す（{hotkey} で復帰）"),
    "win.geometry": ("当前位置：{x}, {y}　尺寸：{w} × {h}", "位置：{x}, {y}　サイズ：{w} × {h}"),
    "win.reset_geometry": ("重置窗口位置", "位置をリセット"),
    "preview.target_obs": ("OBS 推流", "OBS 配信"),
    "preview.target_main": ("主播窗", "配信者ウィンドウ"),
    "preview.bg_obs": ("推流窗底色", "配信の背景色"),
    "preview.sample_all": ("同屏演示", "まとめて表示"),
    "preview.sample_chat": ("普通弹幕", "通常コメント"),
    "preview.sample_gift": ("礼物", "ギフト"),
    "preview.sample_sc": ("SC", "スーパーチャット"),
    "preview.sample_guard": ("上舰", "大航海"),
    "preview.replay": ("重播样例", "サンプルを再生"),
    "preview.bg_game": ("游戏画面", "ゲーム画面"),
    "preview.bg_dark": ("深色", "ダーク"),
    "preview.bg_light": ("浅色", "ライト"),
    "preview.bg_green": ("绿幕", "グリーンバック"),
    "preview.bg_checker": ("透明格", "透過グリッド"),
    "preview.zoom_fit": ("适应面板", "幅に合わせる"),
    "preview.zoom_hint": ("预览缩放（Ctrl + 滚轮也能调）", "プレビュー拡大（Ctrl + ホイールでも可）"),

    "win.tip": (
        "编辑模式下拖动顶部那条可移动窗口，拖右下角可缩放。",
        "編集モードでは上部のバーをドラッグして移動、右下隅でサイズ変更できます。",
    ),

    # 窗口 - OBS / 直播推流

    # 翻译
    "tr.enabled": ("启用实时翻译", "リアルタイム翻訳を有効化"),
    "tr.mode": ("翻译模式", "翻訳モード"),
    "tr.mode_api": ("API 模式（在线翻译服务）", "API モード（オンライン翻訳）"),
    "tr.mode_local": ("本地模型模式（Ollama / 本地 LLM）", "ローカルモデル（Ollama / ローカル LLM）"),
    "tr.provider": ("翻译引擎", "翻訳エンジン"),
    "tr.source": ("源语言", "原文の言語"),
    "tr.target": ("目标语言", "翻訳先の言語"),
    "tr.split_windows": ("按译文语言分窗显示", "翻訳の言語で表示する窓を分ける"),
    "tr.split_hint": (
        "开启后日语译文显示在本地主窗，中文译文显示在推流窗。",
        "オンにすると日本語訳はメイン窓に、中国語訳は配信窓に表示されます。",
    ),
    "tr.speak_japanese": ("朗读主播窗口的日语弹幕", "配信者用ウィンドウの日本語コメントを読み上げる"),
    "tr.speak_japanese_hint": (
        "内置 Kokoro 女声（jf_alpha）离线朗读主播窗口中新弹幕和醒目留言的日语原文或日语译文。回补消息保持静音。",
        "同梱の Kokoro 音声（jf_alpha）で、新着コメントとスーパーチャットの日本語原文・日本語訳をオフラインで読み上げます。履歴の再表示は無音です。",
    ),
    "speech.preview": ("试听日语播报", "日本語音声を試聴"),
    "speech.voice": (
        "内置 Kokoro 语音组件缺失。请完整解压客户端 ZIP 后再试听。",
        "同梱の Kokoro 音声ファイルが見つかりません。クライアントの ZIP をすべて展開してから試聴してください。",
    ),
    "speech.workspace": (
        "无法准备语音工作目录。请检查 Windows 临时目录是否可写、磁盘空间是否充足。",
        "音声の作業フォルダーを準備できません。Windows の一時フォルダーの書き込み権限と空き容量を確認してください。",
    ),
    "speech.launch": (
        "Windows 未能启动内置日语引擎。请检查解压目录中的 kokoro-ja.exe 是否存在，并查看 Windows 安全中心的保护历史记录。",
        "Windows が日本語音声エンジンを起動できませんでした。展開先に kokoro-ja.exe があるか、Windows セキュリティの保護の履歴に記録があるかを確認してください。",
    ),
    "speech.timeout": (
        "日语合成超时，请重新试听。",
        "日本語の音声合成がタイムアウトしました。もう一度試聴してください。",
    ),
    "speech.engine": (
        "内置日语引擎未能完成合成。可在「打开配置目录 → userdata → app.log」查看语音错误。",
        "日本語音声エンジンが合成を完了できませんでした。「設定フォルダを開く → userdata → app.log」で音声エラーを確認できます。",
    ),
    "speech.wav": (
        "未能读取有效的日语语音文件。可在「打开配置目录 → userdata → app.log」查看语音错误。",
        "合成した日本語の音声ファイルを読み込めませんでした。「設定フォルダを開く → userdata → app.log」で音声エラーを確認できます。",
    ),
    "speech.output": (
        "无法播放日语语音。请检查 Windows 默认扬声器或耳机以及应用音量，然后重新试听。",
        "音声を再生できません。Windows の既定のスピーカー・ヘッドホンとアプリの音量を確認して、再度試聴してください。"),
    "tr.show_original": ("同时显示原文（双语）", "原文も表示（バイリンガル）"),
    "tr.only_needed": ("内容已是目标语言时跳过", "既に目標言語ならスキップ"),
    "tr.keep_emotes": ("表情 / 表情包不翻译（保留原图）", "絵文字・スタンプは翻訳しない（画像のまま）"),
    "tr.max_chars": ("单条最大翻译长度", "1件あたりの最大文字数"),
    "tr.concurrency": ("并发请求数", "同時リクエスト数"),
    "tr.timeout": ("超时（秒）", "タイムアウト（秒）"),
    "tr.cache": ("启用翻译缓存", "翻訳キャッシュを有効化"),
    "tr.deepl_key": ("DeepL API Key", "DeepL API キー"),
    "tr.deepl_free": ("使用 DeepL Free 接口", "DeepL Free エンドポイントを使用"),
    "tr.baidu_appid": ("百度翻译 APP ID", "Baidu 翻訳 APP ID"),
    "tr.baidu_key": ("百度翻译密钥", "Baidu 翻訳 秘密キー"),
    "tr.youdao_appid": ("有道翻译应用 ID", "Youdao 翻訳 アプリID"),
    "tr.youdao_key": ("有道翻译应用密钥", "Youdao 翻訳 アプリキー"),
    "tr.google_endpoint": ("Google 自定义接口（留空使用默认）", "Google カスタムURL（空欄で既定）"),
    "tr.ollama_url": ("Ollama 地址", "Ollama のURL"),
    "tr.ollama_model": ("模型名称", "モデル名"),
    "tr.openai_url": ("OpenAI 兼容接口地址", "OpenAI 互換APIのURL"),
    "tr.openai_key": ("API Key", "APIキー"),
    "tr.openai_model": ("模型名称", "モデル名"),
    "tr.temperature": ("温度（Temperature）", "温度（Temperature）"),
    "tr.prompt": ("翻译提示词", "翻訳プロンプト"),
    "tr.prompt_hint": (
        "留空使用内置提示词（推荐）。自定义时可用 {target} 自动填入当前目标语言，"
        "例如「把用户的内容翻译成{target}，只输出译文」；中日互译建议写双向规则或留空。",
        "空欄なら内蔵プロンプトを使用（推奨）。カスタム時は {target} が現在の翻訳先言語に"
        "自動置換されます（例：「ユーザーの内容を{target}に翻訳し、訳文のみ出力」）。"
        "日中相互翻訳では双方向のルールを書くか、空欄のままにしてください。",
    ),
    "tr.prompt_reset": ("恢复内置提示词", "既定プロンプトに戻す"),
    "tr.test_text": ("测试文本", "テスト用テキスト"),
    "tr.test_result": ("译文", "翻訳結果"),
    "tr.testing": ("翻译中…", "翻訳中…"),
    "tr.test_ok": ("翻译成功", "翻訳に成功しました"),
    "tr.test_fail": ("翻译失败：{msg}", "翻訳に失敗：{msg}"),
    "tr.engine_note": (
        "提示：Google 免费接口无需配置即可使用；国内网络建议使用百度 / 有道或本地模型。",
        "ヒント：Google の無料エンドポイントは設定不要です。中国本土では Baidu / Youdao かローカルモデルを推奨します。",
    ),
    "tr.deepseek_key": ("DeepSeek API Key", "DeepSeek APIキー"),
    "tr.deepseek_url": ("接口地址", "APIのURL"),
    "tr.deepseek_model": ("模型名称", "モデル名"),
    "tr.deepseek_note": (
        "DeepSeek 官方接口：在 platform.deepseek.com 创建 API Key 后填到上面即可，"
        "模型填 deepseek-chat（通用）或 deepseek-reasoner（更强推理、更慢）。"
        "接口地址默认 https://api.deepseek.com，一般不用改。",
        "DeepSeek 公式 API：platform.deepseek.com で API キーを作成して貼り付けてください。"
        "モデルは deepseek-chat（汎用）または deepseek-reasoner（高精度・低速）。"
        "URL は既定の https://api.deepseek.com のままで通常は問題ありません。",
    ),
    "tr.local_note": (
        "本地模型：填写 Ollama 或任意 OpenAI 兼容服务（LM Studio / llama.cpp / vLLM）的地址即可，数据不出本机。",
        "ローカルモデル：Ollama または OpenAI 互換サービス（LM Studio / llama.cpp / vLLM）のURLを指定。データは外部に送信されません。",
    ),

    # 内置本地模型（GGUF / llama.cpp）
    "tr.llama_local_label": ("本地模型（GGUF · 拖入即用）", "ローカルモデル（GGUF・ドロップで使用）"),
    "tr.local_model": ("模型文件", "モデルファイル"),
    "tr.local_model_ph": ("把 .gguf 模型文件拖到这里，或点「浏览…」选择", ".gguf モデルをここにドラッグ、または「参照…」で選択"),
    "tr.local_gpu": ("使用显卡加速（Vulkan，A/N/Intel 通用）", "GPU 加速を使用（Vulkan・A/N/Intel 共通）"),
    "tr.local_ctx": ("上下文长度", "コンテキスト長"),
    "tr.local_terms": (
        "附带直播术语对照（主播→配信者、配信→直播），减少误译",
        "ライブ用語の対照を付加（主播→配信者、配信→直播）し誤訳を減らす",
    ),
    "tr.local_prewarm": (
        "启动软件时自动预热模型（推荐）",
        "起動時にモデルを自動ウォームアップ（推奨）",
    ),
    "tr.local_prewarm_hint": (
        "打开软件就在后台加载模型并跑一次空推理，第一条弹幕不用再等加载。"
        "只在启动时多花几秒，之后翻译都是即时的。",
        "起動直後にバックグラウンドでモデルを読み込み、空の推論を 1 回走らせます。"
        "最初のコメントで待たされず、追加の負荷は起動時の数秒だけです。",
    ),
    "tr.local_threads": ("CPU 线程数（0=自动）", "CPU スレッド数（0=自動）"),
    "tr.local_server": ("推理程序（可选）", "推論プログラム（任意）"),
    "tr.local_server_ph": ("留空使用内置 llama-server", "空欄で内蔵 llama-server を使用"),
    "tr.local_load": ("加载模型", "モデルを読み込む"),
    "tr.local_status": ("状态", "状態"),
    "tr.local_loading": ("正在加载模型…（首次较慢）", "モデルを読み込み中…（初回は時間がかかります）"),
    "tr.local_ready": ("模型已就绪，可以开始翻译", "モデルの準備が完了しました"),
    "tr.local_need_model": ("请先选择 .gguf 模型文件", "先に .gguf モデルファイルを選択してください"),
    "tr.local_gguf_note": (
        "内置 llama.cpp（Vulkan 后端）：把任意 .gguf 翻译模型拖进来即可本地翻译，无需安装 Ollama 或 CUDA。"
        "1~2B 的量化模型最合适，显存不足会自动回退 CPU。",
        "内蔵 llama.cpp（Vulkan バックエンド）：任意の .gguf 翻訳モデルをドロップするだけでローカル翻訳できます。"
        "Ollama や CUDA は不要。1〜2B の量子化モデルが最適で、VRAM 不足時は自動で CPU にフォールバックします。",
    ),

    # 过滤
    "flt.show_gifts": ("显示礼物消息", "ギフトを表示"),
    "flt.show_sc": ("显示醒目留言（SC）", "スーパーチャットを表示"),
    "flt.show_guard": ("显示上舰消息", "艦長就任を表示"),
    "flt.show_enter": ("显示进场消息", "入室を表示"),
    "flt.block_keywords": ("屏蔽关键词（逗号分隔）", "除外キーワード（カンマ区切り）"),
    "flt.block_users": ("屏蔽用户名（逗号分隔）", "除外ユーザー名（カンマ区切り）"),
    "flt.min_level": ("最低用户等级", "最低ユーザーレベル"),
    "flt.max_length": ("弹幕最大长度（超出截断）", "最大文字数（超過は切り捨て）"),

    # 快捷键
    "hk.enabled": ("启用全局快捷键", "グローバルホットキーを有効化"),
    "hk.click_through": ("切换穿透 / 编辑模式", "透過／編集モード切替"),
    "hk.visible": ("显示 / 隐藏弹幕窗", "コメント窓の表示／非表示"),
    "hk.settings": ("打开设置", "設定を開く"),
    "hk.clear": ("清空弹幕", "コメントを消す"),
    "hk.stream": ("显示 / 隐藏推流窗", "配信ウィンドウの表示／非表示"),
    "hk.note": (
        "快捷键在直播全屏、其他程序获得焦点时同样生效。点击输入框后按下组合键即可录入。",
        "配信の全画面表示中や他アプリが前面でも有効です。入力欄をクリックしてキーを押すと登録できます。",
    ),
    "hk.conflict": ("快捷键注册失败（可能被占用）：{keys}", "ホットキーの登録に失敗（競合の可能性）：{keys}"),
    "hk.unavailable": (
        "未安装 pynput，全局快捷键不可用。可执行：pip install pynput",
        "pynput が未インストールのためグローバルホットキーは利用できません：pip install pynput",
    ),

    # 方案
    "pf.current": ("当前方案", "現在のプロファイル"),
    "pf.list": ("已有方案", "保存済みプロファイル"),
    "pf.name": ("方案名称", "プロファイル名"),
    "pf.save_as": ("保存为方案", "プロファイルとして保存"),
    "pf.load": ("加载方案", "読み込む"),
    "pf.hint": (
        "方案会把全部设置（含窗口位置）一起保存，可快速切换「游戏画面」「聊天画面」等不同布局。",
        "プロファイルは全設定（ウィンドウ位置を含む）を保存し、「ゲーム用」「雑談用」などのレイアウトを素早く切り替えられます。",
    ),
    "pf.saved": ("方案已保存：{name}", "プロファイルを保存しました：{name}"),
    "pf.loaded": ("已加载方案：{name}", "プロファイルを読み込みました：{name}"),
    "pf.deleted": ("已删除方案：{name}", "プロファイルを削除しました：{name}"),
    "pf.need_name": ("请输入方案名称", "プロファイル名を入力してください"),
    "pf.exists": ("方案名称已存在", "同じ名前のプロファイルが存在します"),

    "pf.preset": ("预设文件", "プリセットファイル"),
    "pf.export_preset": ("导出预设…", "プリセットを書き出す…"),
    "pf.import_preset": ("导入预设…", "プリセットを読み込む…"),
    "pf.preset_filter": ("Milky 预设 (*.json)", "Milky プリセット (*.json)"),
    "pf.preset_hint": (
        "预设只包含外观与窗口尺寸。导入后可预览，点「确定」保存。",
        "プリセットには外観とウィンドウサイズが含まれます。読み込んで確認し、「OK」で保存します。",
    ),
    "pf.exported": ("已导出预设：{path}", "プリセットを書き出しました：{path}"),
    "pf.imported": ("已导入 {count} 项设置（跳过 {skipped} 项）", "{count} 項目を読み込みました（{skipped} 項目はスキップ）"),
    "pf.import_failed": ("这个文件读不了：{error}", "このファイルは読み込めません：{error}"),
    "preset.err.format": ("不是 Milky 弹幕姬的预设文件", "Milky 弾幕姫のプリセットではありません"),
    "preset.err.empty": ("文件里没有可用的设置项", "読み込める設定項目がありません"),
    "preset.err.root": ("文件内容不是预设格式", "ファイルの内容がプリセット形式ではありません"),

    # 关于
    "about.version": ("版本", "バージョン"),
    "update.title": ("客户端更新", "クライアントの更新"),
    "update.check": ("检查更新", "更新を確認"),
    "update.download_restart": ("下载更新并重启", "更新をダウンロードして再起動"),
    "update.progress": ("更新下载进度", "更新のダウンロード進捗"),
    "update.confirm": ("下载 {version} 并安装？更新就绪后，弹幕姬会关闭并重新启动。",
                       "{version} をダウンロードしてインストールしますか？ 更新の準備ができたらアプリを終了し、再起動します。"),
    "update.unavailable": ("GitHub Releases 暂无可安装的 Windows 更新包。", "GitHub Releases にインストール可能な Windows 更新パッケージがありません。"),
    "update.error_network": ("无法连接 GitHub 或下载中断，请检查网络后重试。", "GitHub に接続できないか、ダウンロードが中断されました。接続を確認してもう一度お試しください。"),
    "update.error_rate": ("已达到 GitHub 请求次数限制，请稍后重试。", "GitHub のリクエスト上限に達しました。時間をおいてお試しください。"),
    "update.error_metadata": ("无法验证 GitHub 发布的更新信息，请稍后重新检查。", "GitHub の更新情報を検証できませんでした。時間をおいてもう一度ご確認ください。"),
    "update.error_integrity": ("下载的更新包未通过完整性校验，请重新下载。", "ダウンロードした更新パッケージの整合性を確認できませんでした。再度ダウンロードしてください。"),
    "update.error_disk": ("无法保存下载文件，请检查临时目录的写入权限和可用空间。", "ダウンロードを保存できません。テンポラリフォルダーの書き込み権限と空き容量をご確認ください。"),
    "update.error_unsupported": ("请从完整解压的 Windows 版客户端进行更新。", "展開済みの Windows 版アプリから更新してください。"),
    "update.error_install_location": ("无法在当前位置安装。请将客户端移至可写目录，并将个人数据保存在 _internal 目录之外。",
                                      "現在の場所にはインストールできません。アプリを更新可能なフォルダーに移し、ユーザーデータは _internal の外に保存してください。"),
    "update.error_disk_space": ("磁盘空间不足，请检查临时目录和安装目录所在磁盘的剩余空间。", "テンポラリフォルダーとインストール先のドライブの空き容量をご確認ください。"),
    "update.error_package_invalid": ("更新包内容与所选版本不符，无法安装。", "更新パッケージの内容が選択したバージョンと一致しないため、インストールできません。"),
    "update.error_install_failed": ("无法准备更新或启动安装程序，请检查安装目录后重试。", "更新の準備またはインストーラーの起動に失敗しました。インストール先を確認して再度お試しください。"),
    "update.error_update_busy": ("该客户端目录正在更新，请等待更新结束。", "このアプリのフォルダーでは更新中です。完了までお待ちください。"),
    "update.error_cancelled": ("更新已取消。", "更新をキャンセルしました。"),
    "update.error_install": ("安装更新未完成，请检查安装目录后重试。", "更新のインストールが完了しませんでした。インストール先を確認して再度お試しください。"),
    "update.error_rollback": ("更新未完成，已恢复原版本。", "更新が完了しなかったため、元のバージョンに戻しました。"),
    "update.checking": ("正在检查 GitHub 上的 Windows 版本…", "GitHub の Windows 版を確認しています…"),
    "update.current": ("当前已是最新版本。", "最新版を使用しています。"),
    "update.available": ("发现新版 {version}。下载并校验完成后，客户端会自动重启。请先应用要保留的设置。",
                         "新しいバージョン {version} があります。ダウンロードと検証の後に再起動します。変更した設定は先に適用してください。"),
    "update.downloading": ("正在下载 {version}…", "{version} をダウンロードしています…"),
    "update.preparing": ("正在校验并准备安装更新…", "更新を検証してインストールを準備しています…"),
    "update.installing": ("正在关闭客户端以安装更新…", "更新をインストールするために終了しています…"),
    "update.error": ("更新未完成，请重新检查更新。", "更新が完了しませんでした。もう一度更新を確認してください。"),
    "update.unsupported": ("应用内更新适用于从 GitHub Releases 完整解压的 Windows x64 客户端。",
                           "アプリ内更新は、GitHub Releases からダウンロードして展開した Windows x64 版で利用できます。"),
    "about.author": ("作者", "作者"),
    "about.cache": ("翻译缓存", "翻訳キャッシュ"),
    "about.clear_cache": ("清空翻译缓存", "翻訳キャッシュをクリア"),
    "about.author_value": ("小禾苗（Nae）", "小禾苗（Nae）"),
    "about.made_with": ("由 {author} 制作 · 直播用弹幕姬", "{author} 制作 · 配信用コメントツール"),
    "ui.language": ("界面语言", "表示言語"),
    "about.desc": (
        "接收并显示 DMJ 的直播弹幕和译文，支持透明悬浮窗与 OBS 推流窗口。",
        "DMJ のライブコメントと翻訳を受信して表示します。透過ウィンドウと OBS 配信用ウィンドウに対応しています。",
    ),
    "about.shortcut": ("默认快捷键：F9 穿透切换　F10 显示/隐藏　F11 设置　F12 清屏", "既定ホットキー：F9 透過切替　F10 表示/非表示　F11 設定　F12 クリア"),
    "about.disclaimer": ("仅供个人学习与直播辅助使用，请遵守 B 站社区规范。", "個人の学習・配信補助目的です。Bilibili の規約を遵守してください。"),
    "about.translate_stats": ("翻译缓存：{count} 条", "翻訳キャッシュ：{count} 件"),

    # 提示 / 弹窗
    "msg.saved": ("设置已保存", "設定を保存しました"),
    "msg.invalid_room": ("请输入有效的房间号", "有効なルームIDを入力してください"),
    "msg.restart_needed": ("语言已切换，界面立即生效。", "言語を切り替えました。"),
    "msg.error_title": ("错误", "エラー"),
    "msg.info_title": ("提示", "お知らせ"),
    "msg.native_emote": ("[表情]", "[絵文字]"),
    "msg.confirm_delete": ("确定删除方案「{name}」？", "プロファイル「{name}」を削除しますか？"),
    "msg.copied": ("已复制到剪贴板", "クリップボードにコピーしました"),
    "msg.no_selection": ("请先选择一个方案", "プロファイルを選択してください"),
    "msg.preview_sample": ("示例弹幕：这是一条实时翻译的演示消息。", "サンプル：リアルタイム翻訳のデモコメントです。"),

    # 消息类型标签
    "gift.default": ("礼物", "ギフト"),
    "guard.default": ("舰长", "艦長"),
    "kind.gift": ("礼物", "ギフト"),
    "kind.sc": ("醒目留言", "スーパーチャット"),
    "kind.guard": ("上舰", "艦長就任"),
    "kind.enter": ("进场", "入室"),
    "kind.system": ("提示", "お知らせ"),
    "tpl.gift": ("投喂 {name} ×{count}", "{name} ×{count} を投げました"),
    "tpl.gift_price": ("投喂 {name} ×{count}（¥{price}）", "{name} ×{count}（¥{price}）を投げました"),
    "tpl.guard": ("开通了 {name}", "{name} を登録しました"),
    "tpl.guard_count": ("开通了 {name} ×{count}", "{name} ×{count} を登録しました"),
    "tpl.sc": ("¥{price} · {seconds} 秒", "¥{price} · {seconds} 秒"),
    "tpl.sc_price": ("{kind} · ¥{price}", "{kind} · ¥{price}"),
    "tpl.sc_remaining": ("剩余 {time}", "残り {time}"),
    "tpl.enter": ("进入了直播间", "が入室しました"),
    "tpl.enter_full": ("{name} 进入了直播间", "{name} が入室しました"),
    "tpl.translating": ("翻译中…", "翻訳中…"),
    "tpl.translate_failed": ("翻译失败", "翻訳失敗"),

    # 语言 / 目标语言名称
    "lang.zh": ("简体中文", "簡体字中国語"),
    "lang.ja": ("日本語", "日本語"),
    "lang.en": ("英语", "英語"),
    "lang.ko": ("韩语", "韓国語"),
    "lang.ru": ("俄语", "ロシア語"),
    "lang.fr": ("法语", "フランス語"),
    "lang.de": ("德语", "ドイツ語"),
    "lang.es": ("西班牙语", "スペイン語"),
    "lang.pt": ("葡萄牙语", "ポルトガル語"),
    "lang.th": ("泰语", "タイ語"),
    "lang.vi": ("越南语", "ベトナム語"),
    "lang.ar": ("阿拉伯语", "アラビア語"),
    "lang.auto": ("自动检测", "自動判定"),
    "lang.mutual": ("中日互译（自动判向）", "日中相互翻訳（自動判別）"),
}

_current_lang = LANG_ZH


def set_language(lang: str) -> None:
    global _current_lang
    _current_lang = LANG_JA if lang == LANG_JA else LANG_ZH


def get_language() -> str:
    return _current_lang


def tr(key: str, **kwargs: Any) -> str:
    """取文本，支持 {name} 占位符。缺失键返回键名便于排查。"""
    item = _STRINGS.get(key)
    if item is None:
        text = key
    else:
        text = item[1] if _current_lang == LANG_JA else item[0]
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError):
            return text
    return text


def all_languages() -> list[tuple[str, str]]:
    """翻译目标语言列表： (code, 显示名)。"""
    codes = ["zh", "en", "ja", "ko", "ru", "fr", "de", "es", "pt", "th", "vi", "ar"]
    return [(code, tr(f"lang.{code}")) for code in codes]
