# 网页预设

每套预设包含一个 HTML 入口及其 CSS、JavaScript、图片和字体，可以在断网时加载界面。客户端共用一条 DMJ 接收连接，桌面浮窗、OBS 窗口和页面预设共享这条连接。

## 从可编辑模板开始

在「设置 → 页面预设」点「保存可修改的示例 ZIP」，也可以直接取同一份文件。[下载示例 ZIP](../assets/examples/page-preset-starter.zip?raw=1)

1. 解压 ZIP，用浏览器打开 `index.html` 看样例布局。包中的 `README.md` 有中日文修改步骤。
2. 修改 `manifest.json` 的 `id` 和 `name`；`names.ja` 可选，填写后客户端在日语界面使用它。改配色和间距用 `style.css`，改卡片和消息显示用 `page.js`。
3. 选中清单、HTML、CSS、JS 和自带素材压成普通 ZIP。打开 ZIP 第一层要能看到 `manifest.json`。在「设置 → 页面预设 → 导入页面预设」选中 ZIP，点「应用」。
4. 在设置首项「语言」切换简体中文／日本語；主播和 OBS 两窗会按当前语言重新加载，同场内容静默恢复。调试真实消息映射需要在客户端中导入。

## 文件布局

```text
manifest.json
index.html
style.css
page.js
README.md
```

```json
{
  "schemaVersion": 1,
  "id": "my-studio",
  "name": "我的直播间",
  "names": { "ja": "マイスタジオ" },
  "entry": "index.html"
}
```

`id` 使用 1 至 64 个小写英文字母、数字、下划线或连字符，以字母或数字开头。`entry` 从清单所在目录开始，使用正斜杠指向包内的 `.html` 或 `.htm` 文件。客户端为每个预设分配独立的本地来源。请为脚本、字体和图片使用相对路径。B 站头像和礼物图使用客户端允许的 HTTPS 图片域名。

内置预设分别放在 `assets/page_presets/gemini/`、`dsh/`、`claude/`、`gpt/`，目录名与清单 ID 相同。Gemini 为默认项。

## 导入 ZIP

`manifest.json` 必须放在 ZIP 根目录，HTML 入口和资源可以放在子目录。例如 `entry` 为 `pages/main.html` 时，ZIP 中须确实包含该文件。客户端完成校验后一次性安装到用户数据目录的 `page_presets/<id>/`。内置 ID 和已安装 ID 都有唯一归属。重复导入时会提示冲突，可为新设计换一个 ID。

ZIP 和解包内容各自最多 256 MiB，最多 4,096 个条目。包内使用普通目录和文件，清单最大 64 KiB。HTML、CSS 和 JS 如依赖框架或构建工具，请打包可离线加载的产物。

## 跟随界面语言

宿主在页面脚本执行前提供 `window.MilkyLocale.language`（`zh` 或 `ja`）及 `MilkyLocale.t(中文, 日文)`。静态控件可写成 `<span data-i18n-ja="接続待ち">等待连接</span>`，带图标的按钮将标记加在文字的子元素上。标题、占位文字和无障碍提示支持 `data-i18n-ja-title`、`data-i18n-ja-placeholder`、`data-i18n-ja-aria-label`、`data-i18n-ja-alt`，页面元数据支持 `data-i18n-ja-content`。动态状态用 `MilkyLocale.t('上游在线', '上流オンライン')` 设置。只给界面文案提供译文。聊天原文、昵称和当前窗口的 `displayTranslation` 直接显示后端内容。已有导入预设如只写了一种语言，可参照模板补上另一种语言。

## 接收弹幕

`window.dmjSurface` 在主播浮窗中是 `overlay`，在 OBS 窗口中是 `obs`。两个窗口分别接收相同的协议事件，页面可按窗口选择展示的译文或布局。

启用「显示预设场景背景」时，推流窗口的 `window.dmjStreamScene` 为 `true`，客户端还会给 `<html>` 添加 `dmj-stream-scene` 类。可在页面初始化时直接加载背景，窗口空闲时也应可见。关闭此选项后客户端重新加载推流页面，预设应隐藏场景并使用透明网页背景，让窗口底色透出。

```js
window.addEventListener("dmj-frame", ({ detail: frame }) => {
  // 按 frame.type 处理状态与业务消息，frame.data 包含类型相关字段。
});

window.addEventListener("dmj-reset", () => {
  // 清除当前窗口中的卡片、倒计时和去重记录。
});
```

页面应在加载时同步注册监听。如果使用异步初始化，在监听器注册完成后调用 `window.dispatchEvent(new Event("dmj-ready"))` 以请求重播当前状态。

`detail` 是 DMJ v1 信封，包含 `version`、`type`、`instanceId`、`serverTime` 和客户端标记 `history`。按事件类型还会带上 `data`、`platform`、`online` 等字段。`history` 为布尔值，供页面决定补发的弹幕是否播放入场动画。鉴权由客户端处理，页面只消费事件。显示昵称、正文或译文时使用 `textContent` 等文本接口。

## 使用内置页面适配器

四套内置页面使用 `window.MilkyDMJ.subscribe({ reset, status, upsert, remove })`。新页面可以沿用这个接口。将下列脚本放在含有 `<div id="messages"></div>` 的页面末尾，即可显示消息、更新回补记录并处理撤回。

```js
const list = document.getElementById('messages');
const nodes = new Map();
window.MilkyDMJ.subscribe({
  reset() { nodes.clear(); list.replaceChildren(); },
  upsert(message) {
    const row = nodes.get(message.key) || document.createElement('div');
    row.textContent = [message.name, message.text || message.giftName || message.type, message.displayTranslation]
      .filter(Boolean).join(' · ');
    if (!nodes.has(message.key)) list.append(row);
    nodes.set(message.key, row);
  },
  remove(message) { nodes.get(message.key)?.remove(); nodes.delete(message.key); }
});
```

- `status(frame)` 接收就绪和上游状态。重连、断开和缺少令牌等本地状态另带 `transport`。只有 DMJ 已连接时，`online` 才能用来判断 B 站上游是否在线。
- `upsert(message, previous)` 接收 `chat`、`chat-mirror`、`gift`、`sc`、`guard`、`like`、`room-enter`、`live-start`、`live-end`、`interaction-end` 和 `platform-event`。`sc-delete` 转为对相应卡片调用 `remove`。
- `message.data` 和 `message.platform` 保留协议字段，可读取连击、盲盒、舰队单位及平台扩展数据。`name`、`avatar`、`emojiImgUrl`、`text`、`translations` 和 `giftName` 可直接用于绘制。`amount` 为元；礼物按平台提供的道具价值换算，盲盒开出物的价值不能用于推断购买价格。`startsAt`、`endsAt` 和 `serverTime` 为 Unix 毫秒。缺少金额或时限时对应值为 `null`。
- 同场弹幕按 `key` 合并。`history` 表示断线回补，`replay` 表示窗口恢复或切换后重播。`quiet` 也涵盖历史消息的实时补全。`live(message)` 仅分发实际接收且首次展示的增量，订阅时的已有行和快照只进入 `upsert`。
- 客户端先应用本地屏蔽和长度限制，再按同场弹幕序号向两个窗口分发。页面应按分发顺序追加，遇到已有的 `key` 时原位更新。按 `serverTime` 二次排序可能打乱回补后的弹幕。
- `message.displayTranslation` 是当前窗口的译文。分窗开启时主播窗取日语、OBS 取中文，目标语言缺失时保留原文。关闭分窗后两窗共用主译文。
- 主播窗可调用 `MilkyPin.set(message.key)` 置顶一条弹幕，调用 `MilkyPin.set(null)` 取消。两个窗口通过 `MilkyPin.get()` 读取当前置顶，通过 `dmj-pin` 事件的 `detail` 接收更新。清屏或换场次会同时取消置顶。
- 四套内置预设在主播窗的普通弹幕、跨房弹幕和置顶栏提供「解释」。宿主按弹幕标识取出经过本地过滤的正文，使用主播在原生设置中保存的 Google AI 密钥提问。页面按同一标识在弹幕旁展示日语问答和追问，收起再展开时复用记录。预设、OBS 和语音播报均不接收密钥，OBS 与语音播报也不接收问答内容。
- 有截止时间的 SC 用 `message.displayEndsAt - Date.now()` 计算剩余毫秒。缺少截止时间时省略倒计时，继续响应撤回及宿主的移除通知。
- 四套内置预设共用 `MilkyMessageSections.mount(list, renderCard)`。它在消息列表上方创建固定区。OBS 中多条 SC 每 6 秒轮换，最近一条礼物或上舰共用一个位置，展示到 `message.noticeEndsAt`（最近一次有效赠送后 5 秒）。两种截止时间都采用本机 Unix 毫秒，重播时沿用。导入的页面可在订阅前挂载这个组件，在 `upsert` 中用 `sections.isNotice(message)` 跳过已有独立公告的卡片，对列表卡片调用 `sections.decorate(message, node)` 以支持双窗置顶。这里的 `sections` 为 `mount` 返回值，`renderCard(message, quiet)` 应返回新建的卡片节点。

## 可选的互动演出

预设可以在消息列表与固定区就绪后调用 `MilkyEffects.mount({surface, play, stop, sound, stopSound, cardOnly, motion})`。旧 ZIP 可以继续只订阅 `MilkyDMJ`。窗口模式通过根元素的 `data-dmj-event-motion` 提供；系统减少动态时为 `off`。已有开关调用 `MilkyEffects.setPresetMotion(false)` 可停用事件动画。

- `surface` 是场景容器。`play(effect, layer)` 把临时装饰插入提供的图层，使用 `effect.kind`、`intensity`、`durationMs` 和 `message`。图层的 `data-scope` 为 `scene` 或 `card`。框架负责优先级、期限、撤回和清理，页面可在 `stop()` 回收自建资源。
- 对付费列表卡调用 `sections.decorate(message, node)`，或在可见卡上设置 `node.dataset.dmjPaidKey = message.key`。纯色、轻量或 `cardOnly()` 返回真时，装饰只挂在这张卡上。页面自己切换背景后调用 `MilkyEffects.reconcile()`。
- `sound(message)` 仅在主播端接收符合条件的实时消息；预设自行保存用户的声音开关。`stopSound(key)` 负责中止正在播放的这条消息。`motion(mode)` 接收有效模式。
- 可信连击的多次投递共用一个展示 `key`，每次独立投递有 `eventKey`。用 `comboUpdate` 区分数字更新，用 `comboCount`（十进制字符串）展示本轮总件数，保留大整数精度。`comboHits` 是已接收的有效投递次数，单笔可以含多件礼物。`comboExplicit` 表示本轮已收到平台连击编号和累计数。`comboAmount` 是能确定的本轮累计面值（元）；为 `null` 时省略总额。`count`、`amount` 和 `data` 仍是本次投递的数据。`paidGift` 表示可用于付费礼物演出判断，`blindGift` 区分盲盒。金额显示与演出等级分别处理。
- 缺少完整平台连击信息时，客户端可将同场、同来源、同一可识别赠送者的相同礼物按相邻 5 秒归为一轮。新赠送延长本轮的展示期限，重复投递不会增加件数。卡片按稳定的 `key` 更新，进行中的礼物特效使用相同累计件数。
- 快照重建传入 `reset({snapshot:true})`。清屏、换场和没有代次的重置使用 `snapshot:false`。接口参数均为可选，已有订阅可以忽略新增通知。

## 共享外观设置

`window.MilkyPreferences.get()` 同步读取当前预设的 JSON 对象，默认值为 `{}`。用户修改外观后调用 `window.MilkyPreferences.set(object)` 保存完整对象，最大 16 KiB，重启后继续生效。两个窗口通过 `dmj-preferences` 事件接收新配置，在监听器中从 `event.detail` 应用设置即可。
