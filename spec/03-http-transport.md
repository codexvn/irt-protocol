# 3. HTTP 承载

## 3.1 请求头

| 头 | 必须性 | 出现条件 | 取值 |
|---|---|---|---|
| `IRT-Version` | MUST | 所有 IRT 请求 | `1` |
| `IRT-Accept-Delta` | MUST | 所有 IRT 请求 | 算法列表，逗号分隔，按偏好降序排列 |
| `IRT-Delta` | 增量请求 MUST | 使用增量时 | 注册表中的一个算法名 |
| `IRT-Base` | 增量请求 MUST | 使用增量时 | base 的 SHA-256，小写十六进制 64 字符 |
| `IRT-Result-Hash` | 增量请求 MUST | 使用增量时 | target 的 SHA-256，小写十六进制 64 字符 |
| `Content-Type` | 增量请求 MUST | 使用增量时 | `application/octet-stream` |
| `Content-Encoding` | 可选 | 增量请求 | 标准 HTTP 压缩，对 delta 字节施加 |

普通请求携带前两个头。增量请求携带其余头，其中 `Content-Encoding` 可选。

`Content-Encoding` 遵循 RFC 9110 语义，作用于 delta 字节。服务端 MUST 先按 `Content-Encoding` 解压，再按 `IRT-Delta` 解码。中间件若已自动解压，IRT 层直接处理解压后的字节。

`vcdiff` 的输出未压缩，客户端 SHOULD 施加 `Content-Encoding`。`zdict-zstd` 的输出已压缩，客户端 SHOULD 省略该头或设为 `identity`。

## 3.2 响应头

| 头 | 出现条件 | 取值 |
|---|---|---|
| `IRT-Applied` | 增量请求的 2xx 响应 | 本次请求实际采用的 `IRT-Delta` 值 |
| `IRT-Reject` | `409` 响应 | `no_base` / `bad_delta` |

## 3.3 状态码

| 状态码 | 含义 | 响应 body | 客户端动作 |
|---|---|---|---|
| `2xx` | 增量已还原并转发 | 上游响应 | 写本地缓存 |
| `400` | 头格式错误、哈希长度不符 | 空 | 不重试，记录错误 |
| `409` | 见 `IRT-Reject` | 空 | 不携带增量头，全量重发一次 |
| `415` | 服务端不支持 `IRT-Delta` 的值或 `IRT-Version` | 空 | 移除对应值或改用普通请求，重发 |
| `501` | 服务端未启用 IRT | 空 | 后续请求不携带 `IRT-` 头 |

`400` 的触发条件包括：`IRT-Base` 或 `IRT-Result-Hash` 不是 64 位小写十六进制；`IRT-Delta` 存在但 `IRT-Base` 或 `IRT-Result-Hash` 缺失；`IRT-Version` 不是正整数。

## 3.4 处理顺序

服务端按以下顺序处理增量请求：

```
1. 校验头格式                              失败 → 400
2. 查注册表，IRT-Delta 是否受支持                      不支持 → 415
3. 按 IRT-Base 查缓存                       未命中 → 409 no_base
4. 按 Content-Encoding 解压                  失败 → 409 bad_delta
5. 按 IRT-Delta 解差分，得到 target           失败 → 409 bad_delta
6. 计算 sha256(target)，比对 IRT-Result-Hash  不匹配 → 409 bad_delta
7. 写入缓存
8. 转发上游
```

第 5 步的解码语义由 [algorithms/](algorithms/README.md) 下的条目定义。

第 1 至 6 步均在转发上游之前完成。服务端 MUST NOT 在校验通过前向上游发送任何字节。

## 3.5 示例

增量请求：

```http
POST /v1/responses HTTP/1.1
Host: proxy.example
IRT-Version: 1
IRT-Accept-Delta: vcdiff, zdict-zstd
IRT-Delta: vcdiff
Content-Encoding: zstd
IRT-Base: 3b7f1c9e2a5d8f4b6c0e1a2d3c4b5a69788796a5b4c3d2e1f0a9b8c7d6e5f4a
IRT-Result-Hash: 9e21a3f5c7b9d1e3f0a2c4e6b8d0f2a4c6e8b0d2f4a6c8e0b2d4f6a8c0e2b4d
Content-Type: application/octet-stream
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

普通请求（首轮，或 `409` 后重发）：

```http
POST /v1/responses HTTP/1.1
Host: proxy.example
IRT-Version: 1
IRT-Accept-Delta: vcdiff, zdict-zstd
Content-Type: application/json

<完整 target>
```

响应不携带 `IRT-Applied`。

增量请求，`zdict-zstd` 算法，无 `Content-Encoding`：

```http
POST /v1/responses HTTP/1.1
Host: proxy.example
IRT-Version: 1
IRT-Accept-Delta: vcdiff, zdict-zstd
IRT-Delta: zdict-zstd
IRT-Base: 3b7f1c9e2a5d8f4b6c0e1a2d3c4b5a69788796a5b4c3d2e1f0a9b8c7d6e5f4a
IRT-Result-Hash: 9e21a3f5c7b9d1e3f0a2c4e6b8d0f2a4c6e8b0d2f4a6c8e0b2d4f6a8c0e2b4d
Content-Type: application/octet-stream

<zstd frame with base as dictionary>
```
