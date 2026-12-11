# P2-D10-C5 Worker-0 Read-only Identity Addendum

日期为 2026-12-11，Asia/Shanghai。基线为 `57dbb7924035003111d918daa13f422c1cf27310`。本次身份核查完成，C5 整体验收仍为 BLOCKED。

## Objectives

用户单独授权通过已有 SSH 查看运行 Qwen 的服务器，查明旧 vLLM UNKNOWN 的原因，并补充当前 worker-0 的 Tokenizer、实际模板和渲染环境信息。本授权只覆盖只读身份核查，不包含真实 Gate、模型生成或环境变更。

## Local Environment Work

读取现有仓库规范、最新报告、SSH 配置和历史身份材料。保护上一轮未提交的 C5 修改。使用原已审阅 SSH 参数，包括严格主机密钥检查、仅公钥认证、单次连接、禁用转发与自动更新主机密钥。

核查程序、原始输出、SSH 客户端日志、独立连接收据和 Hash 清单保存在忽略的私有目录 `runs/phase2_identity_audit/worker0_20261211_6f89c60e/`。两次连接分别完成完整身份检查和后续定向源码、启动日志检查，均成功，没有对失败连接重试。

## Remote Environment Work

仅通过 SSH 读取 worker-0 原有 ownership 文件、进程元数据、实际解释器环境的包元数据、Tokenizer 文件、模板、相关源码和限定的启动日志行。

检查期间 PID、启动 tick、部署标识、模型路径及进程身份 Hash 与 C4 prepare/refresh 均一致。该进程 PID 为 419381，启动时间为 `2026-12-02T07:47:08+00:00`，仍拥有其登记的本地监听 socket。没有访问 HTTP Endpoint。

渲染库信息通过该服务命令行指定的 Python 解释器启动短时元数据检查子进程获得，未导入 vLLM、Transformers、Tokenizers 或模型。子进程关闭字节码写入、配置离线环境变量并隐藏 CUDA 设备。检查没有读取模型权重张量。

## Work Completed

### 当前环境信息

| 项目 | 观测结果 | 依据 |
|---|---|---|
| 模型 | Qwen/Qwen3-8B | 已登记的 worker-0 命令行与 ownership |
| Python | 3.12.16 | 服务实际解释器的 sys.version |
| vLLM | 0.34.0，源码 commit `g62d4bc3c7` | 实际环境的 METADATA、`_version.py` 和同一服务启动日志相符 |
| Transformers | 5.22.2 | 实际解释器环境中的唯一包元数据 |
| Tokenizers | 0.23.3 | 实际解释器环境中的唯一包元数据；服务进程 maps 包含该环境的 tokenizers.abi3.so |
| Jinja2 | 3.1.6 | 实际解释器环境中的唯一包元数据 |
| Tokenizer 声明类 | Qwen2Tokenizer | tokenizer_config.json 的 tokenizer_class；未声称从服务内存读取 Python 实例类型 |
| 实际服务窗口 | 8192 | 当前服务的 `--max-model-len` |
| Tokenizer 配置长度 | 131072 | tokenizer_config.json 的 model_max_length；不是服务准入窗口 |
| Tool Call Parser | hermes | 当前服务命令行 |
| 内容格式 | string | CLI 默认 auto；同一 PID 的启动日志明确记录 string，且当前解析源码与日志相符 |
| 实际模板来源 | tokenizer_config.json 内的 chat_template | 无 `--chat-template` 覆盖；配置提供单一字符串模板，带 tools 时解析源码选择 Tokenizer 模板 |

实际模型和 Tokenizer 目录均为 `/mnt/risk-aware-smolagents/remote_models/Qwen3-8B`，没有单独 `--tokenizer` 覆盖。实际解释器为 `/root/miniconda3/envs/risk-agent-vllm/bin/python`，`/proc/PID/exe` 指向同环境的 python3.12。

### vLLM UNKNOWN 的直接原因

旧采集器使用 `lib/python*/site-packages/vllm-*.dist-info/METADATA` 搜索，发现两条路径后即返回 `METADATA_MATCH_COUNT_NOT_ONE`。本次确认以下关系。

```text
lib/python3.1 -> python3.12
lib/python3.12/site-packages/vllm-0.34.0.dist-info/METADATA
```

两条搜索结果具有相同 resolved path、设备号、inode 和 SHA-256，因此是同一个文件被重复匹配。服务实际解释器的包查询只有一个 vLLM distribution。版本源码和服务启动日志也都给出 0.34.0。本次没有修改旧采集器或历史 UNKNOWN 记录。

### Tokenizer 与模板 Hash

| 文件或值 | SHA-256 |
|---|---|
| tokenizer.json | `aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4` |
| tokenizer_config.json | `d5d09f07b48c3086c508b30d1c9114bd1189145b74e982a265350c923acd8101` |
| 实际 Chat Template UTF-8 字节 | `a55ee1b1660128b7098723e0abcd92caa0788061051c62d51cbe87d9cf1974d8` |
| vocab.json | `ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910` |
| merges.txt | `8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5` |

tokenizer.json 为 11,422,654 字节，tokenizer_config.json 为 9,732 字节。文件在检查期间保持稳定，记录的 mtime/ctime 均早于服务进程启动。tokenizer_config.json Hash 与 D9 已归档材料一致。未复制词表或 Tokenizer 完整载荷到本地；本地保存 Hash、文件身份及配置/模板内容。

这些证据属于经审计的 SSH 观测。进程连续性、历史配置 Hash 和文件时间支持其与 C4 环境一致，但不能提供独立签名的历史 Server Attestation，也不证明进程内全部 Python 对象未发生变化。未来真实 Gate 仍须重新核验当时 Worker 身份。

## Files Changed

只新增本报告和 [机器审计补充材料](../audits/p2_d10c5_worker0_identity_20261211.json)。未修改实现代码、测试、旧报告、C4 原始文件或上一轮 C5 冻结材料。

## Artifacts Generated

- 私有原始观测及其源码：`runs/phase2_identity_audit/worker0_20261211_6f89c60e/`。
- 私有证据清单：同目录的 `evidence_manifest.json`，绑定 13 个文件。
- 两次 SSH 各自具有 stdout/stderr、客户端日志、程序 Hash 和连接收据。
- [机器审计补充材料](../audits/p2_d10c5_worker0_identity_20261211.json) 绑定上述证据及历史对照结果。

初始只读程序的通用参数读取器不适用于无值布尔开关；这些开关以第二次观测的 flags 和机器审计中的 corrected_boolean_cli_flags 为准。原始输出保留，没有改写。

## Commands and Tests

使用现有 SSH 别名 `risk-agent-remote`，两次远程命令均为 `python3 -B -u -`，从 stdin 接收绑定 Hash 的只读程序。完整参数来自既有审阅记录，凭据没有复制到文档。两次 SSH exit code 均为 0，客户端日志确认已知主机密钥匹配和公钥认证。stderr 只有已知 Windows TCP Proxy 的启动元数据。

本地验证包括以下项目。

- 两个采集程序通过 AST 语法检查。
- 原始输出、程序、连接收据和私有清单 Hash 交叉核对。
- 核对包元数据、版本源码、启动日志、模板配置及内容格式的一致性。
- 复核 C4 全部 125 个文件和 7 个 Manifest，根 Hash 不变。
- 复核上一轮 C5 Manifest 的 24 个成员，文件大小和 Hash 均不变。
- `git diff --check` 和新增文档敏感信息检查。

没有重跑上一轮 481/16/86 测试，因为实现、测试和冻结输入均未修改。本轮只读核查不构成新的工程测试运行或 JUnit。

## Test Results

身份核查和证据一致性检查通过。C4 根 Manifest 仍为 `ffd81a394ba2622d5cc49765434b3857144909aff964121a152e65fe7e01c51b`，上一轮 C5 Manifest 仍为 `e35ff459080a393dd98a549c50c0b437ea18fc6f4b2bb273cc816745b595d40d`。历史 EPR REJECT、y=null 及全部既有原始结果未改动。

## Acceptance Checklist

- [x] SSH 主机密钥、公钥认证和 Worker ownership 校验。
- [x] 解释旧 vLLM UNKNOWN 的具体根因。
- [x] 实际解释器、包版本、Tokenizer Hash、实际模板和 string 内容格式已记录。
- [x] 与 C4 prepare/refresh 的进程身份一致。
- [x] C4 原始证据和上一轮 C5 冻结产物保持不变。
- [x] 模型请求、HTTP 请求、真实 Agent Run、生产 Nonce、GPU 命令、服务变更、依赖安装、自动重试均为零。
- [ ] 将新身份补充材料经审核接入历史离线计量的证据链。
- [ ] 使用匹配环境精确复现全部 12 条 C4 历史请求的 Token 数。
- [ ] 完成实际模板渲染下的窗口计量与 C5 完整验收。

## Known Issues

原 C4 归档没有 tokenizer_identity 字段。本次补充材料独立保存，没有回填或改写原始身份记录。当前 C5 严格加载器仍会因原归档缺少该字段而拒绝。

本地项目环境没有 Transformers 和 Tokenizers，只有 Jinja2 3.1.6。本次未安装或下载依赖，未在远程执行 Token 复算。已查清当前文件和环境身份，但不能将此视为十二请求校准或窗口验收通过。

## Remaining Work

后续需审查当前补充观测与历史 worker-0 的绑定方式，准备获准的匹配离线渲染环境，完成全部 12 条历史请求和压缩方案的真实计量。不得直接放宽现有计量 Gate，也不得将本次 SSH 授权复用为真实模型 Gate 授权。

## Status: BLOCKED

本次只读身份调查完成。C5 尚未完成真实 Tokenizer 校准和窗口计量，整体保持 BLOCKED。没有申请或启动新的真实 Gate。

## Git Commit

未 Commit、未 Push。上一轮 C5 修改和本次新增审计文档保留在工作区，供审核。
