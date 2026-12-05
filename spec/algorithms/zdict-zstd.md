# zdict-zstd

## 语义

delta 为 zstd 帧（RFC 8878），编码时以 base 的原始字节作为字典。解码时将 base 作为字典传入 zstd 解压器，得到 target。

## 约束

编码端 MUST 以 raw content dictionary 方式使用 base，MUST NOT 使用训练字典（trained dictionary）。raw content dictionary 指将任意字节直接作为字典内容，不要求 zstd 字典格式头部。body MUST 是恰好一个标准 zstd frame，MUST NOT 包含 skippable frame、拼接 frame 或尾随字节。

编码端 MAY 选择任意压缩级别。压缩级别不影响互通。v1 的 zstd frame checksum MUST 为 `0`，window size MUST 不超过 128 MiB（`windowLog <= 27`）。base 为空时，编码端和解码端 MUST 将字典视为不存在，等价于不传字典。

解码端 MUST 以 raw content dictionary 方式传入 base。解码端 MUST NOT 依赖帧头中的 dictionary ID 校验字典，因为 raw content dictionary 不携带 ID。

## 外层压缩

本算法的 body 已是 zstd 帧。客户端 SHOULD 将承载层压缩设为 `identity`；对其再次压缩不改变解码结果，只增加 CPU 开销。

## 处理顺序

```
target = zstd_decompress(body, dictionary=base)
```

## 资源限制

实现 MUST 在创建 zstd 解码器前限制字典大小、解压输出大小、window size 和累计解码工作量。这些限制 MUST 能够在读取完整输出前生效。

字典或输出超过限制时返返回 `413 limit`。格式错误、帧损坏或结果哈希不匹配时返返回 `409 bad_delta`。MUST NOT 把资源超限当作可继续重试的 `bad_delta`。

## 失败条件

以下情况视为解码失败，服务端返回 `409 bad_delta`：

- body 不是恰好一个合法 zstd frame，或包含 skippable、拼接及尾随数据；
- frame checksum 不为 `0`；
- 使用的字典与 `IRT-Base` 对应字节不一致；
- 解压结果与 `IRT-Result-Hash` 不一致。

base 错误时，zstd 可能输出错误内容而不报错，`IRT-Result-Hash` 是唯一的内容校验手段。

## 测试向量

见 [`vectors/zdict-zstd.json`](../../vectors/zdict-zstd.json)。向量只验证解码：给定 base 和 delta，以 base 作 raw content dictionary 解压 MUST 得到 target。base 为空的两条向量按“无字典”解码。

测试向量由 Python `zstandard` 0.25.0 生成，并由 zstd CLI 1.5.7 对非空字典条目交叉验证。CLI 不支持以空文件指定 `--patch-from` 字典，因此空 base 条目以 Python 库结果为准。
