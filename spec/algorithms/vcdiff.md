# vcdiff

## 语义

delta 为 VCDIFF 格式（RFC 3284），以 `IRT-Base` 引用的 base 字节作为 source，还原结果为 target。

body 为未压缩的 VCDIFF 字节。客户端可对其施加 `Content-Encoding`，服务端先按标准头解压再解码。

## 约束

编码端 MUST 产出合法的 VCDIFF delta，使解码器以 base 作为 source 传入时能还原 target。source window 的切分方式由编码器决定。

解码端 MUST 按 RFC 3284 解码。实现 MAY 使用任何符合 RFC 的 VCDIFF 库，编码端与解码端不要求使用同一实现。

编码端 MUST NOT 使用以下 VCDIFF 特性。xdelta3 默认启用 secondary compressor，仅实现基础 VCDIFF 的解码器无法处理该特性。

| 特性 | 原因 |
|---|---|
| secondary compressor | 要求解码端实现额外的压缩器 |
| checksum（`VCD_CHECKSUM`） | 校验由 `IRT-Result-Hash` 承担 |
| application header | 本算法无额外元数据 |

## 处理顺序

```
target = vcdiff_decode(body, source=base)
```

`body` 为按 `Content-Encoding` 解压后的字节。

## 失败条件

以下情况视为解码失败，服务端回 `409`，`IRT-Reject` 为 `bad_delta`：

- body 不是合法 VCDIFF 帧
- VCDIFF 帧使用了被禁止的特性
- 解码结果与 `IRT-Result-Hash` 不一致

## 编码端建议

编码端可自由选择 VCDIFF 编码器。仅输出 `ADD` 指令的编码器格式合法，但无压缩收益。实际实现 SHOULD 使用带匹配能力的编码器（xdelta3、open-vcdiff 等）。

## 测试向量

见 [`vectors/vcdiff.json`](../../vectors/vcdiff.json)。向量只提供 base 和 target，不提供标准 delta 字节，因为编码器不受约束。

因此向量只能验证单一实现自身的编解码一致性，无法验证跨实现互通。实现 SHOULD 另用 xdelta3 CLI 产出 delta 做交叉验证：

```
xdelta3 -e -S none -s base.bin target.bin delta.vcdiff
```

`-S none` 禁用 secondary compressor。产出的 delta 必须能由本实现解码。
