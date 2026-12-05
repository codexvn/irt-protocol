# vcdiff

## 语义

delta 为 VCDIFF 格式（RFC 3284），以 `IRT-Base` 引用的 base 字节作为 source，还原结果为 target。

body 为未压缩的 VCDIFF 字节。客户端可施加承载层压缩：HTTP 使用 `Content-Encoding`，WebSocket 使用 `content_encoding`。服务端先解压再解码。

## 约束

编码端 MUST 产出合法的 VCDIFF delta，使解码器以 base 作为 source 传入时能还原 target。source window 的切分方式由编码器决定，但每个 source 引用都 MUST 位于传入 base 的字节范围内。

解码端 MUST 按 RFC 3284 解码。实现 MAY 使用任何符合 RFC 的 VCDIFF 库，编码端与解码端不要求使用同一实现。

编码端 MUST NOT 使用以下 VCDIFF 特性：

| 特性 | 原因 |
|---|---|
| secondary compressor | 要求解码端实现额外的压缩器 |
| checksum（`VCD_CHECKSUM`） | 校验由 `IRT-Result-Hash` 承担 |
| application header | 本算法无额外元数据 |
| custom code table | 强制使用 RFC 3284 默认 code table |

VCDIFF 文件的 `Hdr_Indicator` MUST 为 `0`，每个 target window 的 `VCD_CHECKSUM` 位 MUST 为 `0`。实现 MUST NOT 接受带 secondary compressor、custom code table、application header 或 checksum 的 delta。

推荐使用以下 xdelta3 参数：

```text
xdelta3 -e -S none -n -A -s base.bin target.bin delta.vcdiff
```

`-S none` 禁用 secondary compressor，`-n` 禁用 VCDIFF checksum，`-A` 禁用 application header。

## 资源限制

VCDIFF 可以在很小的 delta 中请求大段 source/target 数据。实现 MUST 在分配内存前限制：

- target 总输出字节数；
- 单个 target window 的声明长度；
- window 数量和整个 delta 的指令数量；
- 总解码工作量和最大执行时间；
- source 引用允许访问的 base 范围。

达到资源限制时返回 `413 limit`。格式错误、越界 source 引用或被禁止的特性返回 `409 bad_delta`。实现 MUST NOT 先把数据复制到内存，再依赖 `IRT-Result-Hash` 判断是否超限。

## 处理顺序

```text
target = vcdiff_decode(body, source=base)
```

`body` 为完成承载层解压后的字节。

## 失败条件

以下情况返回 `409 bad_delta`：

- body 不是合法 VCDIFF 帧；
- VCDIFF 帧使用了被禁止的特性；
- source 引用越过 base 范围；
- 解码结果与 `IRT-Result-Hash` 不一致。

输出大小或解码工作量超过实现限制时返回 `413 limit`。校验和输出限制发生在转发上游之前。

## 编码端建议

编码端可自由选择 VCDIFF 编码器。仅输出 `ADD` 指令的编码器格式合法，但没有增量收益。实际实现 SHOULD 使用带匹配能力的编码器，例如 xdelta3 或 open-vcdiff。

## 测试向量

见 [`vectors/vcdiff.json`](../../vectors/vcdiff.json)。每条向量包含 base、target、target 的 SHA-256 和参考 xdelta3 编码器产生的标准 delta。解码器 MUST 以 base 作为 source 解码 `encoded`，并得到与 `target_sha256` 匹配的 target。

参考编码参数为 `-S none -n -A`。向量验证基础解码互通；实现 SHOULD 覆盖畸形指令、越界 source 引用、禁用特性和资源限制的负向测试。
