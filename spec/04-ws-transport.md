# 4. WebSocket 承载

## 4.1 握手与版本

WebSocket 承载遵循 RFC 6455。客户端在握手请求中提供应用子协议：

```http
GET /irt HTTP/1.1
Host: proxy.example
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==
Sec-WebSocket-Version: 13
Sec-WebSocket-Protocol: irt.v1
```

服务端选择 `irt.v1` 时返返回 `101 Switching Protocols` 和相同的 `Sec-WebSocket-Protocol`。`Sec-WebSocket-Version: 13` 表示 RFC 6455 的 WebSocket 协议版本，与 IRT 版本无关。

客户端要求 `irt.v1` 而服务端未返回该子协议时，握手不构成 IRT 连接。客户端 MUST 关闭该连接，MAY 对同一调用方请求立即改用 HTTP IRT 承载；失败握手不发送任何 IRT 帧。认证失败、子协议不匹配和其他握手错误使用 HTTP 状态返回，不使用 IRT `error` 帧。未选择 `permessage-deflate` 不影响连接建立，双方按未压缩消息继续。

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
- 当 delta 已由 `zdict-zstd` 压缩，或 `content_encoding` 不是 `identity` 时，发送方 SHOULD 将 `RSV1` 设为 `0`，避免重复压缩。
- JSON 应用消息、未压缩的 VCDIFF 和未压缩响应块可以由发送方按消息选择压缩。

`client_no_context_takeover` 和 `server_no_context_takeover` 不是协议必需条件。实现选择它们时可以避免跨消息保存压缩窗口，便于限制内存和同一连接上交错请求的状态。

## 4.3 连接与标识

一条 WebSocket 连接承载多次请求，IRT 版本在连接上保持不变。所有 IRT 应用数据消息使用 UTF-8 编码的 JSON 文本帧；二进制字段使用 RFC 4648 第 4 节定义的标准 Base64。Ping、Pong 和 Close 控制帧按 RFC 6455 处理，不属于 IRT 消息。

IRT 帧类型对应一条完整的 WebSocket 应用消息。WebSocket 可以在传输层分片，接收方 MUST 先重组完整消息，再按 `RSV1` 处理 `permessage-deflate`，最后解析 JSON。

`id` 由客户端生成，在连接内唯一。一个 `id` 最多对应两次传输：

1. 第一次为增量请求或完整请求。
2. 仅 `no_base`、`bad_delta` 或 `algorithm` 允许使用同一 `id` 发送第二次恢复请求。

收到 `response.end` 后，该 `id` 进入终止状态。收到 `no_base`、`bad_delta` 或 `algorithm` 后，该 `id` 进入待恢复状态，只允许发送一次完整恢复请求；恢复请求得到任何结果后进入终止状态。其他 `error` 直接使该 `id` 进入终止状态。终止状态下的 `id` MUST NOT 作为新请求或第三次传输使用。任何未终止的 `id` 同时只能有一个活动请求。

## 4.4 帧类型

| 方向 | type | 字段 | 说明 |
|---|---|---|---|
| c → s | `request` | `id`、`accept_delta`、`method`、`path`、`headers`、`algorithm`、`base`、`result_hash`、`delta`、`content_encoding` | 增量请求 |
| c → s | `request` | `id`、`accept_delta`、`method`、`path`、`headers`、`body`、`content_encoding` | 完整请求或恢复请求 |
| s → c | `response.start` | `id`、`status`、`applied`、`headers` | 上游开始响应 |
| s → c | `response.chunk` | `id`、`data` | 上游响应字节，Base64 |
| s → c | `response.end` | `id` | 上游响应结束 |
| s → c | `error` | `id`、`code`、`message`、`status` | 请求失败 |
| c → s | `cancel` | `id` | 取消活动请求 |

每个 `request` 帧 MUST 携带 `accept_delta`，其语义与 HTTP 的 `IRT-Accept-Delta` 相同。客户端生成 `algorithm` 恢复请求时 MUST 删除已被拒绝的算法。

## 4.5 请求语义

`method` 与 `path` 是调用方原始请求的方法和路径。`headers` 为对象，键为小写头名，值按 HTTP 语义表示。

`headers` 的每个值 MUST 为字符串；多个同名字段合并时遵循对应 HTTP 语义。非法值类型视为 `invalid`。`headers` MUST NOT 包含逐跳头，包括 `connection`、`proxy-connection`、`upgrade`、`transfer-encoding`、`content-length`、`keep-alive`、`proxy-authenticate`、`proxy-authorization`、`te`、`trailer` 和 `host`。上游 `Host` 由服务端根据目标路由生成。

凭据类头默认不转发。实现 MUST 在未显式配置时移除 `authorization`、`proxy-authorization`、`cookie` 和 `x-api-key` 等头。部署可以通过按路由配置的 allowlist 允许客户端凭据透传；服务端持有上游凭据时 MUST 使用自身凭据替换同名客户端凭据头。

`headers` 中的 `content-type` 描述完整 target 的媒体类型，服务端重建上游请求时 MUST 保留。调用方请求体的 `content-encoding` 只描述转换前的表示，客户端 MUST 先解码再生成 base 和 delta；服务端 MUST NOT 把该头直接用于已解码的 target。

服务端向上游发送完整 target 时，默认使用 identity body，并重新计算 `content-length`。若部署策略要求重新压缩，服务端 MUST 移除原 `content-encoding`，设置新的标准请求编码头，并在发送前完成压缩。目标路由决定上游 `host`，客户端 MUST NOT 覆盖。

`algorithm` 等价于 HTTP 的 `IRT-Delta`，`content_encoding` 等价于 HTTP 的 `Content-Encoding`，省略时视为 `identity`。`content_encoding` 只作用于当前帧的 `delta` 或完整 `body`。

`request` 帧中 `algorithm`、`base`、`result_hash`、`delta` 四个字段 MUST 同时出现或同时省略。全部省略时为完整请求，此时 `body` MUST 出现；四个字段全部出现时为增量请求，且 `algorithm` MUST 出现在同一帧的 `accept_delta` 中。

`response.start.status` 是上游 HTTP 状态。服务端成功还原增量请求时，`response.start.applied` MUST 出现并等于实际采用的算法；完整请求的 `response.start` MUST NOT 携带 `applied`。

## 4.6 错误码

| code | 含义 | 客户端动作 |
|---|---|---|
| `no_base` | base 不在当前缓存作用域 | 使用同一 `id` 发送一次完整 `body` |
| `bad_delta` | 解压、delta 解码或结果哈希校验失败 | 使用同一 `id` 发送一次完整 `body` |
| `algorithm` | 服务端不支持 `algorithm` | 移除该算法，使用同一 `id` 发送一次完整 `body` |
| `limit` | 消息、解压、解码、缓存或并发超过限制 | 终止请求，不自动重试 |
| `invalid` | 帧结构或字段组合无效 | 终止请求；连接级协议错误可以关闭连接 |
| `cancelled` | 服务端接受并终止了取消请求 | 视为请求终止，不等待 `response.*` |
| `upstream` | 上游请求失败 | 根据 `status` 处理；`status` 缺失表示尚未取得上游 HTTP 状态，MUST NOT 重放已交付的响应块 |

`id` 和 `code` 在所有 `error` 帧中 MUST 出现。`message` 为可选诊断字段，MUST NOT 包含凭据、完整请求体或其他敏感数据。`status` 仅在 `code` 为 `upstream` 时允许出现，且在已经取得上游 HTTP 状态时 MUST 出现；连接失败等尚未取得状态的场景省略该字段。其他错误码 MUST NOT 携带 `status`。

`error` 帧出现后，服务端 MUST NOT 再发送该 `id` 的 `response.*` 帧。请求级 `invalid` 可以在发送错误后保持连接；无法解析消息边界、JSON、UTF-8 或超过连接级限制时，服务端 SHOULD 发送 Close 帧并关闭连接。客户端收到无法明确归类的 `invalid` 时 SHOULD 按连接可能关闭处理。

## 4.7 生命周期与流式响应

服务端收到 `cancel` 后 SHOULD 尽力取消上游请求，并发送 `code` 为 `cancelled` 的 `error` 帧。未知或已终止的 `id` 收到 `cancel` 时 SHOULD 忽略。

缓存写入遵循 02-cache.md。target 可能在取消或上游失败前已经写入内存缓存；取消不保证删除该条目。

服务端每从上游读到一段字节即发送 `response.chunk`，不缓冲完整响应。`data` 为上游 HTTP `Content-Encoding` 解压后、应用层解析前的字节。因此，`response.start.headers` MUST 删除 `content-encoding`、`content-length` 和其他只适用于原始压缩流的逐跳字段，只保留与解压后表示一致的字段。每个 `id` 的响应块 MUST 按上游到达顺序发送，MUST NOT 合并、重排或跨请求复用。

若上游在 `response.start` 前失败，服务端发送 `upstream` 错误。若在响应开始后失败，已经发送的响应块仍然有效但流不完整；服务端发送 `upstream` 错误且 MUST NOT 再发送 `response.end`。客户端 MUST 将这种响应标记为不完整。

## 4.8 背压与限制

实现 MUST 配置以下限制：

- 单条 WebSocket 消息和全部帧的最大字节数；
- 单连接未完成请求数量；
- 单请求解压后、delta 解码后和上游响应缓冲的最大字节数；
- 待发送响应队列上限；
- 空闲超时和上游取消超时。

达到请求级限制时返回 `limit`。达到连接级消息、队列或协议限制时，服务端可以发送 Close 帧并以可诊断的关闭原因结束连接。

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
Sec-WebSocket-Extensions: permessage-deflate; client_no_context_takeover; server_no_context_takeover
Authorization: Bearer <caller-token>
```

```http
HTTP/1.1 101 Switching Protocols
Upgrade: websocket
Connection: Upgrade
Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=
Sec-WebSocket-Protocol: irt.v1
Sec-WebSocket-Extensions: permessage-deflate; client_no_context_takeover; server_no_context_takeover
```

增量请求：

```json
{"type":"request","id":"r1","accept_delta":["vcdiff","zdict-zstd"],"method":"POST","path":"/v1/responses","headers":{"content-type":"application/json","x-request-id":"example"},"algorithm":"vcdiff","content_encoding":"zstd","base":"96bcbf252af7c35e111c19837fbb6699c065b80d5d6c3d0222bd65396988b534","result_hash":"e076a0870d66161d33e03c9a080009efdf65246a06c20ccb525fbeba22169b13","delta":"<base64>"}
```

响应：

```json
{"type":"response.start","id":"r1","status":200,"applied":"vcdiff","headers":{"content-type":"text/event-stream"}}
{"type":"response.chunk","id":"r1","data":"<base64>"}
{"type":"response.end","id":"r1"}
```

`no_base` 恢复：

```json
{"type":"error","id":"r1","code":"no_base"}
{"type":"request","id":"r1","accept_delta":["vcdiff","zdict-zstd"],"method":"POST","path":"/v1/responses","headers":{"content-type":"application/json","x-request-id":"example"},"body":"<base64>"}
```

`algorithm` 恢复：

```json
{"type":"error","id":"r1","code":"algorithm"}
{"type":"request","id":"r1","accept_delta":["zdict-zstd"],"method":"POST","path":"/v1/responses","headers":{"content-type":"application/json","x-request-id":"example"},"body":"<base64>"}
```
