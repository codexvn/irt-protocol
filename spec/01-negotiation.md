# 1. 协商

## 1.1 算法标识

`IRT-Delta` 的值是注册表中的算法名。第一版注册两个算法：

| `IRT-Delta` | 含义 |
|---|---|
| `vcdiff` | VCDIFF（RFC 3284）差分 |
| `zdict-zstd` | 以 base 为字典的 zstd 帧（RFC 8878） |

完整注册表见 [algorithms/README.md](algorithms/README.md)。新增算法只改注册表。

## 1.2 外层压缩

外层压缩与差分算法解耦，使用标准 `Content-Encoding` 头表达。服务端处理增量请求时，先按 `Content-Encoding` 解压，再按 `IRT-Delta` 解码。

`vcdiff` 的输出是未压缩指令流，客户端 SHOULD 施加 `Content-Encoding` 以减少传输量。

`zdict-zstd` 的输出已是 zstd 帧，客户端 SHOULD 省略 `Content-Encoding` 或设为 `identity`。对其再压缩不改变解码结果，只增加 CPU 开销。

## 1.3 能力声明

客户端在每个请求上携带 `IRT-Accept-Delta`，包括不使用增量的普通请求。值为客户端能产出的算法名，按偏好降序排列，逗号分隔：

```
IRT-Accept-Delta: vcdiff, zdict-zstd
```

服务端 MUST 在增量请求的 2xx 响应头 `IRT-Applied` 中返回本次请求实际采用的 `IRT-Delta` 值。普通请求的响应不携带该头。

```
IRT-Applied: vcdiff
```

## 1.4 选择规则

客户端按以下顺序选择：

1. 本地有该会话的 base 缓存
2. 从 `IRT-Accept-Delta` 中取第一个未被服务端回 `415` 的算法名；首次发送时直接取列表首项
3. 编码 delta，按算法性质决定是否施加 `Content-Encoding`，若最终 body 字节数超过调用方原始请求 body 的 50%，放弃增量，改发普通请求

客户端对某个算法名收到 `415` 后，将其从对该服务端的可用集合中移除。

第 3 步的比较对象是施加 `Content-Encoding` 之后的 body，这样各算法在同一基准上比较。阈值 50% 为建议值，实现 MAY 调整，但 MUST 在 body 大于原始请求时放弃增量。

服务端收到增量请求后，先按 `Content-Encoding` 解压，再按 `IRT-Delta` 分派解码器。`IRT-Delta` 的值不在注册表内或本实现不支持时，回 `415`。

## 1.5 版本

`IRT-Version` 当前值为 `1`。版本号仅在头字段语义、处理顺序或状态码含义变化时递增。

新增算法不递增版本号，只修改注册表。

服务端不支持请求中的 `IRT-Version` 时，回 `415`，响应 body 为空。客户端收到后改用普通请求重发。

## 1.6 降级

| 状态码 | 触发条件 | 客户端动作 |
|---|---|---|
| `409` | base 不在缓存、delta 无法解码、`IRT-Result-Hash` 不匹配 | 见 02-cache.md 第 2.5 节 |
| `415` | 服务端不支持 `IRT-Delta` 的值或 `IRT-Version` | 移除对应值或改用普通请求，重发 |
| `501` | 服务端未启用 IRT | 后续请求不携带 `IRT-` 头 |

客户端对同一次调用方请求最多发送两次：第一次为增量请求，失败后第二次为普通请求。第二次请求 MUST NOT 携带 `IRT-Delta`、`IRT-Base`、`IRT-Result-Hash`，但 SHOULD 继续携带 `IRT-Accept-Delta` 以维持能力声明。
