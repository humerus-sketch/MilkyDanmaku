# 网页预设

每套预设包含一个 HTML 入口及其 CSS、JavaScript、图片和字体，可以在断网时加载界面。客户端共用一条 DMJ 接收连接，桌面浮窗、OBS 窗口和页面预设共享这条连接。

## 文件布局

```text
manifest.json
index.html
css/style.css
js/page.js
```

```json
{
  "schemaVersion": 1,
  "id": "my-studio",
  "name": "我的直播间",
  "entry": "index.html"
}
```

`id` 使用 1 至 64 个小写英文字母、数字、下划线或连字符，以字母或数字开头。`entry` 从清单所在目录开始，使用正斜杠指向包内的 `.html` 或 `.htm` 文件。客户端为每个预设分配独立的本地来源。请为脚本、字体和图片使用相对路径。B 站头像和礼物图使用客户端允许的 HTTPS 图片域名。

内置预设分别放在 `assets/page_presets/gemini/`、`dsh/`、`claude/`、`gpt/`，目录名与清单 ID 相同。Gemini 为默认项。

## 导入 ZIP

将 `manifest.json`、入口和资源直接放在 ZIP 根目录，再在客户端选择导入。客户端完成校验后一次性安装到用户数据目录的 `page_presets/<id>/`。内置 ID 和已安装 ID 都有唯一归属。重复导入时会提示冲突，可为新设计换一个 ID。

ZIP 和解包内容各自最多 256 MiB，最多 4,096 个条目。包内使用普通目录和文件，清单最大 64 KiB。HTML、CSS 和 JS 如依赖框架或构建工具，请打包可离线加载的产物。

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
- 同场弹幕按 `key` 合并。`history` 表示断线回补，`replay` 表示窗口恢复或切换后重播。仅在两者都为假时播放礼物音效或一次性动效。
- 客户端先应用本地屏蔽和长度限制，再按同场弹幕序号向两个窗口分发。页面应按分发顺序追加，遇到已有的 `key` 时原位更新。按 `serverTime` 二次排序可能打乱回补后的弹幕。
- `message.displayTranslation` 是当前窗口的译文。分窗开启时主播窗取日语、OBS 取中文，目标语言缺失时保留原文。关闭分窗后两窗共用主译文。
- 主播窗可调用 `MilkyPin.set(message.key)` 置顶一条弹幕，调用 `MilkyPin.set(null)` 取消。两个窗口通过 `MilkyPin.get()` 读取当前置顶，通过 `dmj-pin` 事件的 `detail` 接收更新。清屏或换场次会同时取消置顶。
- 有截止时间的 SC 用 `message.displayEndsAt - Date.now()` 计算剩余毫秒。缺少截止时间时省略倒计时，继续响应撤回及宿主的移除通知。
- 四套内置预设共用 `MilkyMessageSections.mount(list, renderCard)`。它在消息列表上方创建固定区。OBS 中多条 SC 每 6 秒轮换，最近一条礼物或上舰共用一个位置，展示到 `message.noticeEndsAt`（首次接收后 5 秒）。两种截止时间都采用本机 Unix 毫秒，重播时沿用。导入的页面可在订阅前挂载这个组件，在 `upsert` 中用 `sections.isNotice(message)` 跳过已有独立公告的卡片，对列表卡片调用 `sections.decorate(message, node)` 以支持双窗置顶。这里的 `sections` 为 `mount` 返回值，`renderCard(message, quiet)` 应返回新建的卡片节点。

## 共享外观设置

`window.MilkyPreferences.get()` 同步读取当前预设的 JSON 对象，默认值为 `{}`。用户修改外观后调用 `window.MilkyPreferences.set(object)` 保存完整对象，最大 16 KiB，重启后继续生效。两个窗口通过 `dmj-preferences` 事件接收新配置，在监听器中从 `event.detail` 应用设置即可。
