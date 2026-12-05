# 2. 缓存语义

## 2.1 base 的引用

base 以其完整字节的 SHA-256 引用，十六进制小写，64 个字符：

```
IRT-Base: 96bcbf252af7c35e111c19837fbb6699c065b80d5d6c3d0222bd65396988b534
```

采用内容哈希而非序号，原因如下：两端无需就轮次序号达成一致；没有会话头的请求也能引用 base；同一作用域内的任意请求可引用缓存条目，不绑定会话。

哈希算法固定为 SHA-256，不参与协商。

## 2.2 缓存内容

服务端缓存 target 的原始字节，即还原后、转发上游之前的完整请求体。缓存条目至少包含：

| 字段 | 说明 |
|---|---|
| body | 解码后的完整请求体字节 |
| content_hash | `sha256(body)`。本条目作为 base 被引用时，即为 `IRT-Base` 的值 |
| scope_id | 内部缓存作用域，不得出现在 IRT 头或帧中 |
| last_access | 最近一次被读取或写入的时间 |
| size | body 字节数 |

IRT 客户端 MUST 在编码 delta 之前完成调用方请求体 `Content-Encoding` 的解码，base 与 target 均为解码后的字节。服务端重建 target 后以 identity 转发；若部署策略要求重新压缩，实现 MUST 使用标准 HTTP `Content-Encoding`，并在转发前重新计算长度。

缓存 MUST 仅存在于进程内存，MUST NOT 主动写入磁盘、对象存储或其他持久化介质。缓存内容可能包含敏感请求，实现 MUST NOT 将 body 写入日志或诊断导出。部署 SHOULD 保护交换分区、页面文件和崩溃转储，避免缓存内容被无控制地持久化。

## 2.3 写入时机

服务端在还原 target、通过 `IRT-Result-Hash` 校验并确认资源限制之后，转发上游之前写入缓存。普通请求（无 `IRT-Delta`）同样在转发前写入。

写入 MUST 先于转发。若 target 或缓存容量超过 2.7 节限制，服务端返返回 `413 limit`，MUST NOT 转发，也 MUST NOT 写入超出限制的条目。

## 2.4 失效

以下情况服务端返回 `409`，并以 `IRT-Reject` 头说明原因：

| `IRT-Reject` | 触发条件 | 含义 |
|---|---|---|
| `no_base` | 缓存条目过期、被淘汰、服务端重启或不在当前作用域 | base 不可用 |
| `bad_delta` | `Content-Encoding` 损坏、delta 无法解码、`IRT-Result-Hash` 不匹配 | 客户端发来的 delta 有缺陷 |

`409` 响应 MUST NOT 带 body。超过资源限制时返返回 `413` 和 `IRT-Reject: limit`；MUST NOT 把资源超限混入 `bad_delta`。

服务端 SHOULD 在日志中记录错误类别，但 MUST NOT 记录完整 body、凭据或 `IRT-Base` 之外的敏感元数据。

## 2.5 恢复与禁用

客户端收到 `409` 后，只允许按 01-negotiation.md 第 1.6 节发送一次完整 target。服务端按 IRT 普通请求处理并写入缓存，下一轮恢复增量。

`no_base` 重发后缓存已更新。`bad_delta` 表明客户端编码器或数据存在缺陷；客户端 SHOULD 在连续两次收到 `bad_delta` 后，对该会话禁用增量，直至一次完整请求成功并重置计数。

## 2.6 校验

服务端还原 target 后 MUST 计算 `sha256(target)` 并与 `IRT-Result-Hash` 比对。不匹配时返回 `409 bad_delta`，MUST NOT 转发上游。

该校验覆盖缓存字节损坏、客户端编码器缺陷和传输损坏。校验发生在任何上游写入之前。

## 2.7 作用域与容量

单租户部署且全部调用方属于同一信任域时，实现 MAY 使用全局内存 LRU。多租户部署 MUST 将调用方凭据派生出的授权主体或配置的信任域纳入缓存键，并在查找 base 时校验作用域。

`IRT-Base` 是内容哈希，不是秘密，单独一个哈希值不足以证明调用方有权使用某个 base。作用域隔离用于防止缓存成员探测和跨租户淘汰干扰，不依赖哈希保密性提供访问控制。

每个部署 MUST 配置以下限制：

- 单条目最大字节数；
- 缓存总字节数；
- 最大条目数和 TTL；
- 每个作用域可占用的最大容量；
- 解压和差分解码可使用的最大内存与 CPU 工作量。

缓存键为 `(scope_id, content_hash)`，实现 MUST 能够在当前作用域内以 O(1) 或 O(log n) 定位条目。过期、淘汰、重启或作用域不匹配对客户端表现为 `409 no_base`。单个 target 超过单条目限制时表现为 `413 limit`。
