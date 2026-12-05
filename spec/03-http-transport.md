# 3. HTTP 承载

## 3.1 请求头

| 头 | 必须性 | 出现条件 | 取值 |
|---|---|---|---|
| `IRT-Version` | MUST | 所有 IRT 请求 | 无前导零的十进制整数；v1 为 `1` |
| `IRT-Accept-Delta` | MUST | 所有 IRT 请求 | 客户端可生成的算法列表，逗号分隔，按偏好降序 |
| `IRT-Delta` | 增量请求 MUST | 使用增量时 | 公共注册算法名或 `x-` 私有算法名 |
| `IRT-Base` | 增量请求 MUST | 使用增量时 | base 的 SHA-256，小写十六进制 64 字符 |
| `IRT-Result-Hash` | 增量请求 MUST | 使用增量时 | target 的 SHA-256，小写十六进制 64 字符 |
| `Content-Type` | 所有带 body 的 IRT 请求 MUST | 请求包含 target 时 | 调用方 target 的原始媒体类型 |
| `Content-Encoding` | 可选 | 增量请求 | 标准 HTTP 压缩，只作用于 delta 字节 |

普通 HTTP 请求不携带任何 `IRT-*` 头。IRT 普通请求携带 `IRT-Version` 和 `IRT-Accept-Delta`，body 为完整 target。增量请求额外携带 `IRT-Delta`、`IRT-Base` 和 `IRT-Result-Hash`。

`Content-Type` 描述 IRT 解码后的 target，MUST NOT 因为它当前是二进制 delta 而替换为 `application/octet-stream`。`IRT-Delta` 本身已经声明了请求体的增量表示。IRT 普通请求同样保留 target 的原始媒体类型。

客户端 MUST 在计算 base、target 和 delta 之前解码调用方原始请求体的 `Content-Encoding`。增量请求上的 `Content-Encoding` 只描述 delta 的外层压缩。IRT 普通请求和完整回退请求发送 identity target；服务端重建后如按部署策略重新压缩，MUST 使用新的标准 `Content-Encoding` 并重新计算 `Content-Length`。

`Content-Encoding` 遵循 RFC 9110。服务端 MUST 先按 `Content-Encoding` 解压，再按 `IRT-Delta` 解码。中间件若已自动解压，IRT 层直接处理解压后的字节。

`vcdiff` 的输出未压缩，客户端 SHOULD 施加 `Content-Encoding`。`zdict-zstd` 的输出已经是 zstd 帧，客户端 SHOULD 省略 `Content-Encoding` 或设为 `identity`。

## 3.2 响应头

| 头 | 出现条件 | 取值 |
|---|---|---|
| `IRT-Applied` | 增量请求已还原并转发后的响应 | 本次请求实际采用的 `IRT-Delta` 值 |
| `IRT-Reject` | `409`、`413` 或 `415` 响应 | `409`：`no_base` / `bad_delta`；`413`：`limit`；`415`：`algorithm` / `version` |

## 3.3 状态码

| 状态码 | 含义 | 响应 body | 客户端动作 |
|---|---|---|---|
| 上游 HTTP 状态 | 请求已还原并转发 | 上游响应 | 按上游状态处理 |
| `400` | 头格式错误、哈希格式错误、版本语法错误 | 空 | 不重试 |
| `409` | base 不可用或 delta 损坏，见 `IRT-Reject` | 空 | 按 1.6 节发送一次完整 target |
| `413` | 请求体、解压输出、解码输出或缓存条目超过限制 | 空 | 不重试 |
| `415 algorithm` | 服务端不支持 `IRT-Delta` | 空 | 记录算法不支持，按 1.6 节发送一次完整 target |
| `415 version` | 版本语法正确但服务端不支持 | 空 | 移除全部 `IRT-*` 头后发送一次普通 HTTP 请求 |
| `501` | 服务端未启用 IRT | 空 | 移除全部 `IRT-*` 头，后续请求不再发送 IRT 头 |

`IRT-Base` 或 `IRT-Result-Hash` 不是 64 位小写十六进制、`IRT-Delta` 不存在于 `IRT-Accept-Delta`、`IRT-Delta` 存在但缺少 base 或结果哈希、包含 body 的 IRT 请求缺少 `Content-Type`、必需头重复或为空时返回 `400`。`400` 和 `413` 不触发协议级恢复。

响应带有 `IRT-Applied` 时，状态和 body 来自上游，可能包括上游自身的 `409` 或 `415`。响应带有 `IRT-Reject` 时，表示 IRT 层在转发前拒绝了请求。

版本检查先于算法检查。`IRT-Version` 不是 1.5 节定义的无前导零十进制整数时返回 `400`；语法正确但不受支持时返回 `415 version`。版本与算法同时不受支持时返回 `version`。

## 3.4 处理顺序

服务端按以下顺序处理：

```text
1. 校验头语法和必需字段组合                         失败 → 400
2. 校验 IRT 版本语法                               失败 → 400
3. 校验版本支持                                   失败 → 415 version
4. 校验 IRT-Delta 是否受支持                      失败 → 415 algorithm
5. 在当前缓存作用域按 IRT-Base 查找 base           未命中 → 409 no_base
6. 限制原始请求体和 Content-Encoding 输出大小      超限 → 413 limit
7. 按 Content-Encoding 解压                        格式错误 → 409 bad_delta
8. 按 IRT-Delta 解码并限制输出和工作量             格式错误 → 409；超限 → 413
9. 校验 target 大小                                超限 → 413 limit
10. 计算 sha256(target)，比对 IRT-Result-Hash      不匹配 → 409 bad_delta
11. 淘汰旧缓存并写入 target，或按策略淘汰            失败 → 413 limit
12. 重建上游请求并转发
```

第 7 至 10 步中，任何失败都 MUST NOT 向上游发送请求体。内存分配 MUST 在实际增长前执行上限检查，MUST NOT 依赖捕获内存耗尽异常实现限制。

## 3.5 转发前重建

服务端构造发往上游的请求时 MUST 默认移除调用方凭据类头。部署可以通过按路由配置的 allowlist 允许透传；服务端持有上游凭据时 MUST 使用自身凭据替换同名客户端凭据头。上游 `Host` MUST 根据目标路由重新生成。

服务端从增量请求构造发往上游的请求时 MUST：

1. 删除全部 `IRT-*` 头。
2. 将 body 替换为完整 target。
3. 保留调用方 target 的 `Content-Type`。
4. 删除描述 delta 的 `Content-Encoding`。
5. 重新计算 `Content-Length`；使用分块传输时 MUST NOT 保留原值。
6. 仅在部署策略明确要求时重新压缩 target，并设置新的标准 `Content-Encoding`。

## 3.6 示例

增量请求：

```http
POST /v1/responses HTTP/1.1
Host: proxy.example
IRT-Version: 1
IRT-Accept-Delta: vcdiff, zdict-zstd
IRT-Delta: vcdiff
Content-Encoding: zstd
IRT-Base: 96bcbf252af7c35e111c19837fbb6699c065b80d5d6c3d0222bd65396988b534
IRT-Result-Hash: e076a0870d66161d33e03c9a080009efdf65246a06c20ccb525fbeba22169b13
Content-Type: application/json
Content-Length: 512

<zstd(vcdiff(target, base))>
```

成功响应：

```http
HTTP/1.1 200 OK
IRT-Applied: vcdiff
Content-Type: text/event-stream

<上游响应>
```

IRT 普通请求（首轮或 `409` / `415 algorithm` 后的恢复）：

```http
POST /v1/responses HTTP/1.1
Host: proxy.example
IRT-Version: 1
IRT-Accept-Delta: vcdiff, zdict-zstd
Content-Type: application/json
Content-Length: 121

<完整 target>
```

响应不携带 `IRT-Applied`。`415 version` 或 `501` 后的普通 HTTP 请求不携带任何 `IRT-*` 头，其他请求头与 body 相同。

增量请求，使用 `zdict-zstd`，无外层 `Content-Encoding`：

```http
POST /v1/responses HTTP/1.1
Host: proxy.example
IRT-Version: 1
IRT-Accept-Delta: vcdiff, zdict-zstd
IRT-Delta: zdict-zstd
IRT-Base: 96bcbf252af7c35e111c19837fbb6699c065b80d5d6c3d0222bd65396988b534
IRT-Result-Hash: e076a0870d66161d33e03c9a080009efdf65246a06c20ccb525fbeba22169b13
Content-Type: application/json

<zstd frame with base as dictionary>
```
