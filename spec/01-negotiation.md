# 1. 协商

## 1.1 算法标识

`IRT-Delta` 的值是注册表中的公共算法名，或以 `x-` 开头的私有算法名。公共算法名 MUST 出现在注册表中；私有算法由实现自行约定，服务端不支持时按 `415 algorithm` 降级。第一版注册两个算法：

| `IRT-Delta` | 含义 |
|---|---|
| `vcdiff` | VCDIFF（RFC 3284）差分 |
| `zdict-zstd` | 以 base 为字典的 zstd 帧（RFC 8878） |

完整注册表见 [algorithms/README.md](algorithms/README.md)。新增公共算法只修改注册表；私有 `x-` 算法不进入注册表。

## 1.2 外层压缩

外层压缩与差分算法解耦。HTTP 使用标准 `Content-Encoding`，WebSocket 使用请求帧中的 `content_encoding`。WebSocket 的 `permessage-deflate` 属于传输层，先于 IRT 字段处理，不改变本节的语义。

`vcdiff` 的输出是未压缩指令流，客户端 SHOULD 施加外层压缩以减少传输量。

`zdict-zstd` 的输出已是 zstd 帧，客户端 SHOULD 将外层压缩设为 `identity`。对其再次压缩不改变解码结果，只增加 CPU 开销。

## 1.3 能力声明

`IRT-Accept-Delta` 声明算法列表，语义随方向变化：请求头表示发送方可生成的算法，响应头表示发送方可解码的算法。算法名区分大小写，公共算法名或 `x-` 私有算法名按偏好降序排列，逗号分隔，前后空白忽略。

```
IRT-Accept-Delta: vcdiff, zdict-zstd
```

HTTP 承载中，增量请求只携带 `IRT-Delta`，不携带 `IRT-Accept-Delta`；服务端在 `415` 响应中以 `IRT-Accept-Delta` 返回可解码的算法列表，见 1.6 节。WebSocket 承载在握手请求和响应中各携带一次，见 04-ws-transport.md 第 4.1 节。

服务端成功还原并转发增量请求时 MUST 在响应头 `IRT-Applied` 中返回本次实际采用的 `IRT-Delta` 值。该头适用于上游返回的任何 HTTP 状态；本地协议错误响应不携带。普通请求的响应不携带该头。

```
IRT-Applied: vcdiff
```

## 1.4 选择规则

客户端按以下顺序选择算法：

1. 本地有该会话的 base 缓存，且该服务端未以 `415 algorithm` 拒绝过所选算法。
2. 取本地算法列表中首个未被该服务端拒绝的算法。
3. 编码 delta，按算法性质决定是否施加外层压缩。若编码并压缩后的字节数超过调用方原始请求 body 的 50%，放弃增量并发送完整 target。

客户端对某个算法名收到 `415 algorithm` 后，按 1.6 节处理：服务端响应携带 `IRT-Accept-Delta` 且与客户端可用集合有交集时，改用交集中的算法重发一次增量；否则将其从对该服务端和路径的可用集合中移除，改用一次完整 target。

第 3 步比较施加外层压缩之后的字节数。阈值 50% 为建议值，实现 MAY 调整，但 MUST NOT 发送大于完整 target 的 delta。

服务端收到增量请求后，先完成承载层压缩处理，再按 `IRT-Delta` 分派解码器。`IRT-Delta` 既不是公共注册值也不是已配置的私有值，或本实现不支持该值时，返回 `415 algorithm`，并在响应中携带 `IRT-Accept-Delta` 列出可解码的算法。

## 1.5 版本

HTTP 承载使用 `IRT-Version: 1`。WebSocket 承载在握手时使用子协议 `irt.v1`，连接建立后不再在 `request` 帧中传递版本。两种表示具有相同的 v1 语义。

`IRT-Version` MUST 为无前导零的 ASCII 十进制整数，取值范围 `1` 到 `2147483647`。格式错误、`0` 或超出范围返回 `400`。格式正确但服务端不支持该版本时返回 `415`，`IRT-Reject: version`，响应 body 为空。

WebSocket 服务端未选择 `irt.v1` 时，握手不构成 IRT 连接。版本协商失败发生在 HTTP 升级阶段，不使用 WebSocket `error` 帧。

新增公共算法不递增版本号，只修改注册表。

## 1.6 降级与重发

同一次调用方请求最多传输两次。第一次传输为增量请求或 IRT 普通请求，具体规则见 1.4；任何协议级恢复只能使用第二次传输。第二次传输无论结果如何，客户端都 MUST NOT 再为同一调用方请求发起协议级重试。

| 结果 | 第一次传输 | 第二次传输 |
|---|---|---|
| `409 no_base` | 增量请求 | 完整 target 的 IRT 普通请求 |
| `415 algorithm`，响应 `IRT-Accept-Delta` 与客户端可用集合有交集 | 增量请求 | 使用交集中的算法重发增量 |
| `415 algorithm`，无交集或响应未携带列表 | 增量请求 | 记录该算法不受支持，发送完整 target 的 IRT 普通请求 |
| `415 version` | HTTP IRT 请求 | 移除全部 `IRT-*` 头，发送普通 HTTP 请求 |
| `413` | 任意请求 | 不重试 |
| `501` | HTTP IRT 请求 | 移除全部 `IRT-*` 头，发送普通 HTTP 请求 |

HTTP 的 IRT 普通请求携带 `IRT-Version`，不携带 `IRT-Delta`、`IRT-Base`、`IRT-Result-Hash`、`IRT-Accept-Delta`，body 为完整 target。普通 HTTP 请求不携带任何 `IRT-*` 头。

WebSocket 的恢复请求复用原 `id`。`no_base` 恢复时省略增量字段，携带完整 `body`。`algorithm` 恢复时按上表处理。`413` 终止请求，不进行恢复。

WebSocket 子协议协商失败发生在调用方请求传输之前，不消耗两次传输预算。客户端随后改用 HTTP 承载时，该 HTTP 传输是第一次传输。

`400` 表示请求格式错误，客户端 MUST NOT 自动重试。其他非协议错误由承载层或调用方处理。
