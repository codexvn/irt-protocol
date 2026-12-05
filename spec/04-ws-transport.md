# 4. WebSocket 承载

## 4.1 握手与版本

WebSocket 承载遵循 RFC 6455。客户端在握手请求中提供应用子协议和算法声明：

```http
GET /irt HTTP/1.1
Host: proxy.example
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==
Sec-WebSocket-Version: 13
Sec-WebSocket-Protocol: irt.v1
IRT-Accept-Delta: vcdiff, zdict-zstd
```

服务端选择 `irt.v1` 时返回 `101 Switching Protocols`、相同的 `Sec-WebSocket-Protocol`，并在响应中声明自己可解码的算法：

```http
HTTP/1.1 101 Switching Protocols
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=
Sec-WebSocket-Protocol: irt.v1
IRT-Accept-Delta: vcdiff, zdict-zstd
```

`Sec-WebSocket-Version: 13` 表示 RFC 6455 的 WebSocket 协议版本，与 IRT 版本无关。

`IRT-Accept-Delta` 的语义随方向变化：请求头声明客户端可生成的算法，响应头声明服务端可解码的算法。连接建立后，客户端 MUST 只使用两个列表交集中的算法。任一方省略该头时，视为接受全部已注册算法。

客户端要求 `irt.v1` 而服务端未返回该子协议时，握手不构成 IRT 连接。客户端 MUST 关闭该连接，MAY 对同一调用方请求立即改用 HTTP IRT 承载；失败握手不发送任何 IRT 帧。认证失败、子协议不匹配和其他握手错误使用 HTTP 状态返回，不使用 IRT `error` 帧。

认证 MUST 发生在握手层或处理 `101` 之前。部署 SHOULD 使用 TLS 验证调用方身份；浏览器客户端还 SHOULD 校验 `Origin`。`Sec-WebSocket-Accept` 只证明服务端理解握手，不提供身份认证。

握手请求中的 `Authorization` 或 Cookie 用于认证 IRT 端点，客户端 MUST NOT 默认把它们写入 `headers`；只有显式配置为上游凭据时才能进入请求帧。

## 4.2 permessage-deflate

双方 MAY 按 RFC 7692 协商 `permessage-deflate`：

```http
Sec-WebSocket-Extensions: permessage-deflate; client_no_context_takeover; server_no_context_takeover
```

该扩展在连接级协商，发送方按单条数据消息的 `RSV1` 决定是否压缩。协商成功不代表每条消息都使用压缩：

- `RSV1=1` 时，接收方 MUST 按 RFC 7692 解压该消息。
- `RSV1=0` 时，接收方 MUST NOT 对消息载荷执行 `permessage-deflate` 解压。
- Ping、Pong 和 Close 控制帧不使用该扩展。
- 二进制帧 MUST NOT 使用该扩展。
- 文本帧中的 JSON 应用消息可以由发送方按消息选择压缩。

`client_no_context_takeover` 和 `server_no_context_takeover` 不是协议必需条件。实现选择它们时可以避免跨消息保存压缩窗口，便于限制内存和同一连接上交错请求的状态。

## 4.3 连接、标识与帧类型

一条 WebSocket 连接承载多次请求，IRT 版本在连接上保持不变。Ping、Pong 和 Close 控制帧按 RFC 6455 处理，不属于 IRT 消息。

IRT 使用两类应用数据消息：

- 文本帧承载 JSON 控制消息，字段为 UTF-8。
- 二进制帧承载原始字节，包括增量请求的 delta、完整请求的 body 和上游响应块。

二进制帧的载荷以一个帧头开始：

```text
+--------+--------+--------+------------------+
| kind   | id_len |  id    | payload          |
| 1 byte | 1 byte | 0-255  | rest of frame    |
+--------+--------+--------+------------------+
```

| 字段 | 说明 |
|---|---|
| `kind` | `0x01`：请求体（delta 或完整 body）；`0x02`：上游响应块 |
| `id_len` | `id` 的字节长度，1 到 255 |
| `id` | 与控制消息相同的 ASCII `id` |
| `payload` | 原始字节，不做 Base64 |

`id` 由客户端生成，在连接内唯一，MUST 为 1 到 255 字节的 ASCII 字符串。一个 `id` 对应一次请求生命周期。

客户端先发送 `request` 控制消息，再发送 `kind=0x01` 的二进制帧。服务端 MUST 在收到与 `request` 的 `id` 匹配的完整二进制帧之后才开始处理。响应方向上，服务端按上游到达顺序发送 `kind=0x02` 的二进制帧。

## 4.4 控制消息

| 方向 | type | 字段 | 说明 |
|---|------|---|---|
| c → s | `request` | `id`、`method`、`path`、`headers`、`algorithm`、`base`、`result_hash`、`content_encoding` | 增量请求 |
| c → s | `request` | `id`、`method`、`path`、`headers`、`content_encoding` | 完整请求或恢复请求 |
| s → c | `response.start` | `id`、`status`、`applied`、`headers` | 上游开始响应 |
| s → c | `response.end` | `id` | 上游响应结束 |
| s → c | `error` | `id`、`status`、`code`、`message` | 请求失败 |
| c → s | `cancel` | `id` | 取消活动请求 |

## 4.5 请求语义

`method` 与 `path` 是调用方原始请求的方法和路径。`headers` 为对象，键为小写头名，值按 HTTP 语义表示。

`headers` 的每个值 MUST 为字符串；多个同名字段合并时遵循对应 HTTP 语义。`headers` MUST NOT 包含逐跳头，包括 `connection`、`proxy-connection`、`upgrade`、`transfer-encoding`、`content-length`、`keep-alive`、`proxy-authenticate`、`proxy-authorization`、`te`、`trailer` 和 `host`。上游 `Host` 由服务端根据目标路由生成。

凭据类头默认不转发。实现 MUST 在未显式配置时移除 `authorization`、`proxy-authorization`、`cookie` 和 `x-api-key` 等头。部署可以通过按路由配置的 allowlist 允许客户端凭据透传；服务端持有上游凭据时 MUST 使用自身凭据替换同名客户端凭据头。

`headers` 中的 `content-type` 描述完整 target 的媒体类型，服务端重建上游请求时 MUST 保留。调用方请求体的 `content-encoding` 只描述转换前的表示，客户端 MUST 先解码再生成 base 和 delta；服务端 MUST NOT 把该头直接用于已解码的 target。

服务端向上游发送完整 target 时，默认使用 identity body，并重新计算 `content-length`。若部署策略要求重新压缩，服务端 MUST 移除原 `content-encoding`，设置新的标准请求编码头，并在发送前完成压缩。目标路由决定上游 `host`，客户端 MUST NOT 覆盖。

`algorithm` 等价于 HTTP 的 `IRT-Delta`，`content_encoding` 等价于 HTTP 的 `Content-Encoding`，省略时视为 `identity`。`content_encoding` 只作用于 `kind=0x01` 二进制帧的 `payload`。

`request` 控制消息中 `algorithm`、`base`、`result_hash` 三个字段 MUST 同时出现或同时省略。全部省略时为完整请求；全部出现时为增量请求，且 `algorithm` MUST 属于 4.1 节确定的算法交集。

`response.start.status` 是上游 HTTP 状态。服务端成功还原增量请求时，`response.start.applied` MUST 出现并等于实际采用的算法；完整请求的 `response.start` MUST NOT 携带 `applied`。

## 4.6 错误

```json
{"type":"error","id":"r1","status":409,"code":"no_base","message":"base not in cache"}
```

| 字段 | 必须性 | 说明 |
|---|---|---|
| `id` | MUST | 对应的请求 |
| `status` | MUST | HTTP 状态码整数，语义与 HTTP 承载一致 |
| `code` | 可选 | 仅当客户端需据此改变后续动作时出现。v1 注册 `no_base`、`algorithm` |
| `message` | 可选 | 诊断信息，MUST NOT 包含凭据、完整请求体或其他敏感数据 |

`status` 为 `4xx` 或 `5xx` 时表示 IRT 层拒绝或上游失败。上游已返回 HTTP 状态时，`status` 等于该上游状态；尚未取得上游状态（连接失败、超时）时，`status` 为 `502`。`status` 为 `409` 时 `code` MUST 为 `no_base`；`status` 为 `415` 时 `code` MUST 为 `algorithm`。其他 `status` MUST NOT 携带 `code`。

`error` 帧出现后，服务端 MUST NOT 再发送该 `id` 的 `response.*` 帧或二进制帧。请求级错误后连接保持可用。无法解析消息边界、JSON、帧头或超过连接级限制时，服务端 SHOULD 发送 Close 帧并关闭连接。

## 4.7 生命周期与流式响应

服务端收到 `cancel` 后 SHOULD 尽力取消上游请求，随后 MUST NOT 再发送该 `id` 的任何帧。未知或已终止的 `id` 收到 `cancel` 时 SHOULD 忽略。客户端发送 `cancel` 后 MUST 停止等待该 `id` 的响应。

缓存写入遵循 02-cache.md。target 可能在取消或上游失败前已经写入内存缓存；取消不保证删除该条目。

服务端每从上游读到一段字节即发送 `kind=0x02` 二进制帧，不缓冲完整响应。`payload` 为上游 HTTP `Content-Encoding` 解压后、应用层解析前的字节。因此，`response.start.headers` MUST 删除 `content-encoding`、`content-length` 和其他只适用于原始压缩流的逐跳字段，只保留与解压后表示一致的字段。每个 `id` 的响应块 MUST 按上游到达顺序发送，MUST NOT 合并、重排或跨请求复用。

若上游在 `response.start` 前失败，服务端发送 `error`，`status` 为上游状态或 `502`。若在响应开始后失败，已经发送的响应块仍然有效但流不完整；服务端发送 `error` 且 MUST NOT 再发送 `response.end`。客户端 MUST 将这种响应标记为不完整。

## 4.8 背压与限制

实现 MUST 配置以下限制：

- 单条 WebSocket 消息和全部帧的最大字节数；
- 单连接未完成请求数量；
- 单请求解压后、delta 解码后和上游响应缓冲的最大字节数；
- 待发送响应队列上限；
- 空闲超时和上游取消超时。

超过请求级限制时发送 `status` 为 `413` 的 `error`。超过连接级消息、队列或协议限制时，服务端可以发送 Close 帧并以可诊断的关闭原因结束连接。

## 4.9 示例

握手：

```http
GET /irt HTTP/1.1
Host: proxy.example
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==
Sec-WebSocket-Version: 13
Sec-WebSocket-Protocol: irt.v1
IRT-Accept-Delta: vcdiff, zdict-zstd
Sec-WebSocket-Extensions: permessage-deflate; client_no_context_takeover; server_no_context_takeover
Authorization: Bearer <caller-token>
```

```http
HTTP/1.1 101 Switching Protocols
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=
Sec-WebSocket-Protocol: irt.v1
IRT-Accept-Delta: vcdiff, zdict-zstd
Sec-WebSocket-Extensions: permessage-deflate; client_no_context_takeover; server_no_context_takeover
```

增量请求：

```json
{"type":"request","id":"r1","method":"POST","path":"/v1/responses","headers":{"content-type":"application/json","x-request-id":"example"},"algorithm":"vcdiff","content_encoding":"zstd","base":"96bcbf252af7c35e111c19837fbb6699c065b80d5d6c3d0222bd65396988b534","result_hash":"e076a0870d66161d33e03c9a080009efdf65246a06c20ccb525fbeba22169b13"}
```

随后一条二进制帧，`kind=0x01`、`id="r1"`、`payload` 为 zstd 压缩后的 VCDIFF 字节。

响应：

```json
{"type":"response.start","id":"r1","status":200,"applied":"vcdiff","headers":{"content-type":"text/event-stream"}}
```

随后若干条 `kind=0x02`、`id="r1"` 的二进制帧，最后：

```json
{"type":"response.end","id":"r1"}
```

`no_base` 恢复：

```json
{"type":"error","id":"r1","status":409,"code":"no_base"}
{"type":"request","id":"r1","method":"POST","path":"/v1/responses","headers":{"content-type":"application/json","x-request-id":"example"}}
```

随后一条 `kind=0x01`、`id="r1"` 的二进制帧，`payload` 为完整 target。

`algorithm` 恢复（服务端未在握手中声明算法列表时）：

`{"type":"error","id":"r1","status":415,"code":"algorithm"}`

客户端按 1.6 节处理。