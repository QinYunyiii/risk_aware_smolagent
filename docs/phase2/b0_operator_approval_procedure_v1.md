# B0 Operator Approval Procedure v1

状态：**PROPOSED / NOT APPROVED / NOT EXECUTABLE**。本说明不签发或执行批准。
目标为 `READY_TO_REQUEST_B0_OPERATOR_APPROVAL`，不是 B0_APPROVED 或 B0_EXECUTED。

## 1. 角色和前提

独立 Operator 审核并签名；Agent/Codex 只持有公共验证信息。
签名私钥必须留在独立工作站或 Agent 用户不可访问的 Operator 存储，不使用 Codex 可读的
SSH Key、GitHub Deploy Key 或模型 API Key 代替。不得把签名私钥放入仓库、runs、环境变量或日志。
所有测试密钥仅在隔离测试进程内存中产生，没有安装到生产信任配置。

验证使用成熟 `cryptography` 的 Ed25519。独立可选依赖文件为
`requirements-operator-approval.txt`，不替换原冻结依赖；本次离线验收使用系统已安装的 41.0.7，未联网安装。
在其他环境部署该可选依赖须走当地依赖审核流程；没有库或信任配置时不能执行 B0。

## 2. 审核最终代码与 Manifest

在审核后的工作副本中核实：

```bash
git status --short
git rev-parse HEAD
git show --stat HEAD
sha256sum docs/phase2/audits/p2_d5_day4_pilot_manifest_v1.json
```

工作区须干净。签名中的 `repository_commit` 必须填**本次实现提交完成后的最终 SHA**，
不能用开发开始时的 `8fcf3ee...` 或在签名后修改代码。
Pilot Manifest SHA-256 应为
`de5acfa60be5c660cf693b3aa1f047fc6bb3f26fd8d55858484fa720dd15cad5`。
同时复核 Day 4.3 报告、测试收据、待审批 JSON 和 TaskSpec/Verifier/Catalog Binding Hash。

## 3. 审核 B0 范围和预算

| 项目 | 唯一申请范围或上限 |
| --- | --- |
| Scope | GATE_B0_MODELS_PREFLIGHT |
| Candidate | pilot_day4_01 |
| Checkpoint | cp_138eade3c4a7e5f7cd8663ecc35990b419e13b91 |
| Worker / Endpoint | worker-1 / https://localhost:8001/v1 |
| HTTP | 一次 GET /v1/models |
| Network / Model requests | 1 / 0 |
| Prompt / Completion tokens | 0 / 0 |
| Branches / Actions | 0 / 空列表 |
| Wall / Provider wall budget | 最多 30 秒 / 30 秒 |
| Approval validity | 最多 600 秒，带时区的 issued_at / expires_at |
| 自动重试 / Failover / 生成 | 0 / 0 / 0 |

声明模型为 Qwen/Qwen3-8B、版本 Qwen3-8B-modelscope-snapshot、context 8192，
均来自已审核配置，尚不是当前服务器事实。历史 worker-1 → GPU 2 也不是新鲜证据。
B0 只能核实 HTTPS、TLS/hostname、鉴权、HTTP 状态和返回的 Model ID。
权重实际版本/替换、物理 GPU、Worker 进程所有权和 vLLM 进程延续性必须在 B1 前单独可信审计。
本阶段不批准 B1；B0 成功也不能升级权限。

## 4. 建立独立公共信任来源

本次没有生成生产私钥，也没有安装真实公钥。缺失时返回 `BLOCKED_BY_OPERATOR_TRUST_ANCHOR`。
Operator 在独立环境创建专用 Ed25519 签名私钥，建议加密 PKCS8、私有存储权限 0600，
保管加密口令；只把 **32-byte raw Ed25519 公钥**交给部署管理员。
raw 公钥指纹定义为 `sha256:` 加公钥原始 32 bytes 的 SHA-256 小写十六进制。
通过与待审批文件不同的可信渠道人工核对指纹和 Operator 身份，并保存来源记录。
仅有一个公钥文件不构成可信来源；不从审批 JSON、普通 YAML 或环境变量选择公钥。

生产固定读取 `/etc/risk-agent/operator/b0-trust.json`，不接受路径参数或动态 verifier import。
本说明的 `/etc`、`/var/lib` 路径均属于**本地 WSL Agent 主机**，不是远端 Qwen 容器。
Agent UID 必须不同于独立 Operator（本实现 Operator UID 固定 0），不能以 root 运行 Agent。
配置、公钥及所有祖先目录必须 root 所有、无符号链接，Agent 不可写；ACL 可写也会拒绝。
配置内固定公钥指纹、key_id、operator_id、source_id 和 Ledger 身份，运行期间变化即拒绝。

以下系统配置由独立管理员自行审核执行，**不是本阶段授权 Codex 执行的命令**：

```bash
# AGENT_GROUP 必须替换为实际 Agent 所属组。
sudo install -d -o root -g AGENT_GROUP -m 0750 /etc/risk-agent/operator
sudo install -d -o root -g AGENT_GROUP -m 0750 /var/lib/risk-agent/operator
```

管理员将公共 raw key 安装在第一个目录，root:AGENT_GROUP、0440。
公共配置的确切字段为：schema_version=1、key_id、operator_id、source_id、public_key_path、
public_key_fingerprint、ledger_path、ledger_id、ledger_device、ledger_inode、journal_device、journal_inode。
不得从待审批文件复制未核实的公钥或指纹；私钥永远不进入这些目录。

## 5. 预建并固定持久 Ledger

仅复用原 `NonceLedger` / `claims` 表，不建立第二套消费数据库。
固定位置 `/var/lib/risk-agent/operator/nonces.sqlite3`，不能使用 runs 或临时目录。
管理员首次配置时先确认 DB、`-journal` 均不存在；已存在时停止审计，不覆盖或清空。
使用 SQLite 初始化：

```sql
PRAGMA journal_mode=PERSIST;
CREATE TABLE claims (nonce TEXT PRIMARY KEY, digest TEXT NOT NULL);
CREATE TABLE operator_ledger_identity (ledger_id TEXT NOT NULL);
-- 由 Operator 提供全新唯一 generation ID，以绑定参数插入唯一一行 ledger_id。
```

Operator 插入 ledger_id 并提交，关闭连接，确认预建 `nonces.sqlite3-journal` 保留。
DB 和 journal 均 root:AGENT_GROUP、0660；目录保持 root:AGENT_GROUP、0750，Agent 不可创建/删除文件。
将两个文件的 `st_dev` / `st_ino` 和 generation ID 登记到上述只读公共配置（root:AGENT_GROUP、0440）。
生产打开使用 mode=rw，既不 CREATE 数据库也不 CREATE 表；每次验证 inode、父目录、权限、
schema、quick_check、generation、journal，写入采用 PERSIST 和 synchronous=FULL。
故障、锁、损坏、删除、替换均失败关闭，绝不能为了可用性新建空 Ledger。

同一 Nonce 在进程重启、批准失败或执行中断后不可恢复。
不要恢复旧 DB 到同一 generation；若存储丢失，停止，审计未完成请求，由 Operator 创建新 generation，
重新绑定配置并作废旧批准。签名消息包含 ledger_id，旧 generation 的签名不能迁移到新 DB。
管理员备份、轮换和灾难恢复须独立审核，不把直接改写 DB 或任意代码执行当作受支持的管理入口。

## 6. 独立 Operator 签署

待审批文件为 `docs/phase2/audits/p2_d5_day4_3_b0_operator_request_v1.json`，
其中 approved、real_execution_authorized、live_gate_b_authorized 均为 false。
它没有有效 Commit/日期/Nonce/签名，不能直接作为批准加载。

在独立签名环境，Operator **审核同意后**复制 `authorization_payload_draft`，自行填写
approval_id、approved_by（须与可信配置 operator_id 相同）、最终 Commit、issued_at、expires_at
和全新 Nonce；不改变范围或放宽预算。日期必须带 UTC offset，过期后需要重新人工批准，不能自动续期。
检查 key_id 和 ledger_id 与独立部署记录一致。

规范化签名消息为 UTF-8 JSON，ensure_ascii=false、sort_keys=true、separators=(',',':')、
allow_nan=false，不做 Unicode normalization；保留 JSON 数值表示，不把 30 和 30.0 混换。
所有授权字段均签入，额外签入 schema_version、signature_algorithm、key_id、authorization_digest、
domain_separation、ledger_id。域固定 `risk-agent-live-gate-b0-approval-v1`，算法仅 Ed25519。
重复 JSON Key、NaN、额外公钥/算法字段和 B1 域都拒绝。

人工签名步骤可在独立工作站使用以下 API（本阶段 Codex 不执行签名）：

```python
from risk_agent.intervention.live_gate_authorization import LiveGateAuthorization
from risk_agent.intervention.trusted_operator_verifier import signing_document, signing_message, validate_b0_caps

# payload 是 Operator 已审核并完成填写的普通字典。
for name in ("candidate_ids", "checkpoint_ids", "permitted_actions", "allowed_network_destinations"):
    payload[name] = tuple(payload[name])
authorization = LiveGateAuthorization(**payload)
validate_b0_caps(authorization)
document = signing_document(authorization, independently_verified_key_id, independently_verified_ledger_id)
message = signing_message(authorization, independently_verified_key_id, independently_verified_ledger_id)

# 以下仅由独立 Operator 在其签名环境执行。路径及预期指纹由 Operator 独立提供。
import base64, getpass, hashlib, os
from pathlib import Path
from cryptography.hazmat.primitives.serialization import load_pem_private_key, Encoding, PublicFormat
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from risk_agent.intervention.trusted_operator_verifier import canonical_bytes

password = getpass.getpass("Encrypted Operator key password: ").encode()
if not password:
    raise ValueError("Use the independently managed encrypted private key")
private_key = load_pem_private_key(Path(operator_private_key_path).read_bytes(), password=password)
if not isinstance(private_key, Ed25519PrivateKey):
    raise ValueError("Only Ed25519 is accepted")
raw_public = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
if "sha256:" + hashlib.sha256(raw_public).hexdigest() != independently_verified_fingerprint:
    raise ValueError("Operator public key fingerprint differs")
document["signature"] = base64.b64encode(private_key.sign(message)).decode("ascii")
fd = os.open(operator_private_approval_output_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "wb") as output:
    output.write(canonical_bytes(document))
    output.flush()
    os.fsync(output.fileno())
```

签名文件保存于私有审批存储，0600、新文件独占创建，不提交 Git，不在终端打印原始签名或 Nonce。
生产模块只验证，没有签名器、密钥生成或批准签发接口。

## 7. 检查签名，不消费 Nonce

在 Agent 端，以本项目原 TaskSpec Binding 和冻结配置构造
`TrustedOperatorApprovalVerifier.from_operator_config(root=..., binding=..., settings=...)`。
用 `decode_signed_approval(private_file_bytes)` 解析，再调用 `.verify(envelope)`。
它只使用固定公共配置，核实签名、完整 scope、Commit、Manifest、Model/Endpoint/Worker、预算和有效期。
检查签名不调用模型，不消费 Ledger Nonce；任何错误均拒绝，不自动换 Key 或降级 Fake Verifier。
生产入口不接受 `Ed25519B0ApprovalVerifier` 的原始公钥实例或测试 Fake Verifier 作为信任根。

## 8. 后续经单独授权执行 B0

本阶段不执行此步。Operator 审核并单独允许 B0 后，使用
`open_b0_operator_session(root=..., binding=..., settings=..., envelope=...)`。
它无 key/verifier/ledger/path 注入参数；核验干净的最终 Commit、固定信任根后，原子消费 Nonce。
只有由此入口登记的 Session 才能构造真实 models GET 的 HTTPTransport；每 Session 的发送许可仅一次。
`open_live_session()` 的旧依赖注入入口不接受 B0，测试 Session 也不能转入真实网络。
`scripts/preflight_live_gate_b.py` 仍然只有 DRY_RUN，没有执行开关。

之后同一受控调用中的 `models_preflight()` 只请求固定 `/v1/models`，严格 CA/hostname、
trust_env=false、redirect=false、HTTP retries=0。401/TLS/超时/身份/预算错误立即停止。
沿用 Day 4.2 请求前后门禁和有限 I/O Timeout，不宣称已证明进程级绝对截止或服务器端强制取消。

## 9. 执行后核查

未来实际 B0 收据须保存 approval_id/授权 digest、最终 Commit、Manifest、独立公钥指纹来源、
Ledger generation、请求起止时间/延迟、HTTP 状态、返回 Model ID、请求次数=1、生成次数=0、
Client 关闭和异常类别。原始凭据、私钥、Authorization header 不进入审计输出。
核对 Nonce 确已持久登记，复用同一批准必须拒绝；失败也不能清除消费记录。
签名检查通过或 GET 200 都不自动批准 B1。完成 B0 后仍需独立服务端审计和单独 B1 审批。

## 10. 当前交付边界

真实公钥/指纹、Operator 配置和持久 Ledger 均尚未由独立 Operator 提供或安装。
本阶段只有测试签名和 Mock GET，真实网络/生成/生产私钥/有效生产批准均为零。
独立 Operator 权限和已审核应用入口是本地安全边界，不声称能防御恶意管理员、
直接 DB 回滚/改写或已获任意 Python/系统代码执行的攻击者。
