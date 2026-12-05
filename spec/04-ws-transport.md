# 4. WebSocket 承载

## 4.1 连接与标识

一条 WebSocket 连接承载多次请求。协议版本在首个 `request` 帧中声明，服务端沿用至连接关闭。此后每个请求相互独立。

所有帧为 UTF-8 编码的 JSON 文本帧。二进制数据字段使用标准 Base64（RFC 4648 第 4 节）。

`id` 由客户端生成，在连接内唯一。`error` 后的恢复请求 MUST 复用原 `id`；服务端收到同一 `id` 的第二个 `request` 帧时视为恢复请求，MUST NOT 作为新请求处理。

## 4.2 帧类型

| 方向 | type | 字段 | 说明 |
|---|---|---|---|
| c → s | `request` | `id`、`version`、`accept_delta`、`method`、`path`、`headers`、`algorithm`、`base`、`result_hash`、`delta`、`content_encoding` | 增量请求 |
| c → s | `request` | `id`、`version`、`accept_delta`、`method`、`path`、`headers`、`body`、`content_encoding` | 普通请求 |
| s → c | `response.start` | `id`、`status`、`applied`、`headers` | 上游开始响应 |
| s → c | `response.chunk` | `id`、`data` | 上游响应字节，Base64 |
| s → c | `response.end` | `id` | 上游响应结束 |
| s → c | `error` | `id`、`code`、`status`、`message` | 请求失败 |
| c → s | `cancel` | `id` | 取消进行中的请求 |

`request` 帧的 `version` 等价于 HTTP 的 `IRT-Version`，首个 `request` 帧必须携带，后续帧可省略。`accept_delta` 为客户端能产出的算法名列表，等价于 HTTP 的 `IRT-Accept-Delta`。`method` 与 `path` 为调用方原始请求的方法与路径。`headers` 为对象，键为小写头名，值为调用方原始请求头，MUST NOT 包含逐跳头（`connection`、`transfer-encoding`、`upgrade` 等）。`algorithm` 为本帧实际采用的算法名，等价于 `IRT-Delta`。`content_encoding` 等价于 HTTP 的 `Content-Encoding`，省略时视为 `identity`。

`request` 帧中 `algorithm`、`base`、`result_hash`、`delta` 四个字段必须同时出现或同时省略。全部省略时为普通请求，此时 `body` 必须出现。`content_encoding` 作用于 `delta` 或 `body`，服务端先解压再解码。`headers` 中的 `content-encoding` 描述调用方原始请求体的编码，IRT 客户端 MUST 在编码 delta 之前完成解码；`content_encoding` 描述 IRT 层对 delta 的压缩。两者独立。

服务端不支持 `version` 声明的版本时，回 `error`，`code` 为 `unsupported`，`message` 说明版本不受支持，并关闭连接。此时客户端不重发，改用 HTTP 承载或放弃。算法名不受支持时同一 `code` 下连接保持打开，客户端移除该算法名后重发。

## 4.3 错误码

| code | 对应 HTTP | 客户端动作 |
|---|---|---|
| `no_base` | `409` | 不携带增量字段，重发同一 `id` |
| `bad_delta` | `409` | 同上 |
| `unsupported` | `415` | 移除该算法名，重发 |
| `not_enabled` | `501` | 关闭连接，后续改用 HTTP |
| `upstream` | — | 上游失败，按 `status` 处理 |

`status` 仅在 `upstream` 时出现，值为上游 HTTP 状态码。

`error` 帧出现后，该 `id` 的请求终止，服务端不再发送 `response.*` 帧。

## 4.4 流式响应

服务端每从上游读到一段字节即发送一帧 `response.chunk`，不缓冲完整响应。`response.chunk` 的 `data` 为上游字节的 Base64 编码，MUST 按上游到达顺序发送，MUST NOT 合并或重排。Base64 使传输体积增加约 33%，后续版本 MAY 改用二进制帧。

上游响应结束后，服务端发送 `response.end`。上游出错时发送 `error`，`code` 为 `upstream`。

## 4.5 示例

增量请求：

```json
{"type":"request","id":"r1","version":1,"accept_delta":["vcdiff","zdict-zstd"],"method":"POST","path":"/v1/responses","headers":{"content-type":"application/json","authorization":"Bearer ..."},"algorithm":"vcdiff","content_encoding":"zstd","base":"3b7f...","result_hash":"9e21...","delta":"<base64>"}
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
{"type":"request","id":"r1","version":1,"accept_delta":["vcdiff","zdict-zstd"],"method":"POST","path":"/v1/responses","headers":{"content-type":"application/json","authorization":"Bearer ..."},"body":"<base64>"}
```

`unsupported` 恢复：

```json
{"type":"error","id":"r1","code":"unsupported"}
{"type":"request","id":"r1","version":1,"accept_delta":["vcdiff","zdict-zstd"],"method":"POST","path":"/v1/responses","headers":{"content-type":"application/json","authorization":"Bearer ..."},"algorithm":"zdict-zstd","base":"3b7f...","result_hash":"9e21...","delta":"<base64>"}
```
