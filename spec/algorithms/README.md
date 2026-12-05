# 算法注册表

`IRT-Delta` 的公共值在本表中登记；以 `x-` 开头的私有值按第 3 节处理。每个公共条目定义完整的解码语义、约束与失败条件。外层压缩不属于算法名；HTTP 使用 `Content-Encoding`，WebSocket 使用 `content_encoding` 和可选的 `permessage-deflate`。

## 第一版注册

| `IRT-Delta` | 差分方式 | 外部标准 | 条目 |
|---|---|---|---|
| `vcdiff` | VCDIFF | RFC 3284 | [vcdiff.md](vcdiff.md) |
| `zdict-zstd` | zstd 字典 | RFC 8878 | [zdict-zstd.md](zdict-zstd.md) |

## 新增算法

新增算法通过修改本注册表完成，不递增 `IRT-Version`。每个新算法需要：

1. 一个唯一的算法名，小写字母、数字、连字符
2. 一份条目文档，定义解码语义、约束、失败条件
3. 一组测试向量，放在 `vectors/<算法名>.json`
4. 引用的外部标准有稳定的公开规范

## 私有算法

以 `x-` 开头的算法名保留给私有扩展，例如 `x-mydiff`。私有算法可以作为 `IRT-Delta` 或能力列表中的值使用，但不登记到公共注册表，也不保证跨实现互通；对端不支持时返返回 `415 algorithm`。
