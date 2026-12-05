# zdict-zstd

## 语义

delta 为 zstd 帧（RFC 8878），编码时以 base 的原始字节作为字典。解码时将 base 作为字典传入 zstd 解压器，得到 target。

## 约束

编码端 MUST 以 raw content dictionary 方式使用 base，MUST NOT 使用训练字典（trained dictionary）。raw content dictionary 指将任意字节直接作为字典内容，不要求 zstd 字典格式头部。

编码端 MAY 选择任意压缩级别。压缩级别不影响互通。

解码端 MUST 以 raw content dictionary 方式传入 base。解码端 MUST NOT 依赖帧头中的 dictionary ID 校验字典，因为 raw content dictionary 不携带 ID。

## 外层压缩

本算法的 body 已是 zstd 帧。客户端 SHOULD 省略 `Content-Encoding` 或设为 `identity`；对其再压缩不改变解码结果，只增加 CPU 开销。

## 处理顺序

```
target = zstd_decompress(body, dictionary=base)
```

## 失败条件

以下情况视为解码失败，服务端回 `409`，`IRT-Reject` 为 `bad_delta`：

- body 不是合法 zstd 帧
- 解压结果与 `IRT-Result-Hash` 不一致

base 错误时，zstd 可能输出错误内容而不报错，`IRT-Result-Hash` 是唯一的校验手段。

## 测试向量

见 [`vectors/zdict-zstd.json`](../../vectors/zdict-zstd.json)。向量只验证解码：给定 base 和 delta，以 base 作字典解压必须得到 target。
