# IRT — Incremental Request Transfer

IRT 是 LLM 请求体增量传输协议。客户端将本轮请求体相对上一轮的差异发送给服务端，服务端以缓存的旧请求体还原完整内容后转发上游。

本仓库仅包含协议规范与一致性测试向量，不提供 SDK。实现方可用任意语言按规范自行实现。

当前状态为 v1 草稿，语义和线格式尚未冻结。

## 规范

| 文件 | 内容 |
|---|---|
| [00-overview.md](spec/00-overview.md) | 目标、范围、术语、分层模型 |
| [01-negotiation.md](spec/01-negotiation.md) | 能力声明、算法选择、降级 |
| [02-cache.md](spec/02-cache.md) | base 引用、缓存语义、失效与恢复 |
| [03-http-transport.md](spec/03-http-transport.md) | HTTP 头、状态码、处理顺序 |
| [04-ws-transport.md](spec/04-ws-transport.md) | WebSocket 帧类型与错误码 |
| [algorithms/README.md](spec/algorithms/README.md) | 算法注册表 |
| [algorithms/zdict-zstd.md](spec/algorithms/zdict-zstd.md) | 算法条目：zdict-zstd |
| [algorithms/vcdiff.md](spec/algorithms/vcdiff.md) | 算法条目：vcdiff |

## 协议概览

```
客户端                                                服务端
  本轮 body = target
  上轮 body = base（本地缓存）
  delta = Encode(target, base)
                                                     缓存中存在 base？
  IRT-Delta: vcdiff        ───────────────────────►   命中 → 解压 → 解码
  Content-Encoding: zstd
  IRT-Base: sha256(base)                               校验 sha256(target)
  IRT-Result-Hash: sha256(target)                      通过 → 转发，写缓存
  body: zstd(vcdiff(target, base))                     失败 → 409 / 413
  ◄────────────────────────────────────────────── 2xx / 409 / 413
  409 → 第二次请求发送完整 target；413 → 不重试
  算法不支持时响应 415 和 IRT-Accept-Delta；客户端从列表中选出可用算法，
  第二次请求改用该算法重发增量，无共同算法时发送完整 target
```

## 关键词

**MUST、MUST NOT、SHOULD、SHOULD NOT、MAY** 按 [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) 和 [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174) 解释。

## 效果

### 真实流量

数据来源为一组真实的 LLM API 请求日志，共 8704 条记录。按会话取相邻两条 body 大于 2 KiB 的请求配对，得到 8036 对。对每对的后者分别做单条 zstd 压缩，以及以前者为字典的 zstd 压缩（即 `zdict-zstd`），取中位数：

| 请求协议 | 配对数 | body 中位 | zstd 单独压缩 | `zdict-zstd` |
|---|---|---|---|---|
| OpenAI Responses | 7995 | 207 KiB | 51.4 KiB | 0.5 KiB |
| Anthropic Messages | 20 | 181 KiB | 70.7 KiB | 3.8 KiB |

中位数低两个数量级，均值只低约 14%。差距来自少数轮次：上下文压缩、工具结果替换这类变化让相邻两轮的 body 几乎没有共享内容，`zdict-zstd` 退化为全量传输，使均值上升。

### 构造向量

`vectors/vcdiff.json` 的 13 条向量由 xdelta3 3.1.1 以 `-S none -n -A` 生成，并由 `vcdiff-decoder` 0.2.0 交叉解码。`vectors/zdict-zstd.json` 的 13 条向量由 Python `zstandard` 0.25.0 压缩级别 3 生成，非空字典条目另由 zstd CLI 1.5.7 的 `--patch-from` 交叉解码。

其中与 LLM 请求形态相关的三条：

| 向量 | target | `zdict-zstd` | 占比 |
|---|---|---|---|
| 多一轮对话 | 283 KiB | 3.7 KiB | 1.3% |
| 少一轮对话（上下文压缩） | 269 KiB | 47 B | 0.02% |
| 中间插入一块 4 KiB 内容 | 20 KiB | 4.0 KiB | 20% |

其余向量用于验证边界条件（空 body、单字节变化、头部字段长度变化等），不用于评估压缩比。其中头部字段长度变化一条：target 相对 base 整体偏移一个字节，`zdict-zstd` 仍只需 23 B。

重新生成向量需要 xdelta3、zstd CLI、Python `zstandard` 和 `vcdiff-decoder`，运行 `python vectors/gen.py`。

### 小 body

body 小于约 1 KiB 时 `zdict-zstd` 无收益：11 B 的 body 压缩后为 15 B。规范未规定最小 body 阈值，实现 SHOULD 自行设定。

## 许可

规范文本采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。测试向量采用 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)。
