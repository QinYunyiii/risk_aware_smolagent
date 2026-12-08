"""Generate/check an UNAPPROVED budget revision. No live mode or nonce claiming."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'src')]
import yaml
from risk_agent_d92.budget_revision import (proposal, dependencies, MANIFEST_PATH, BUDGET_PATH,
    CLOCK_COMMIT, TIME_PROTOCOL, TIME_SCHEMA, STATE)
from risk_agent_d91.time_evidence import require

REQUEST_PATH = 'docs/phase2/p2_d9_continuation_authorization_request_v2.md'
REPORT_PATH = 'docs/phase2/daily_reports/p2_d9_continuation_budget_revision_report.md'


def documents(manifest: dict, budget: dict, manifest_sha: str) -> tuple[str,str]:
    binding = (f"Revision code freeze：`{manifest['revision_code_freeze_commit']}`。\n"
               f"Clock code freeze：`{CLOCK_COMMIT}`。\n"
               f"Manifest SHA-256：`{manifest_sha}`。\n")
    request = '''# Continuation28 budget revision v2 — authorization request

Status: PROPOSED_NOT_APPROVED_NOT_EXECUTABLE。
本文件是一份可单独审批的预算修订和执行范围申请，尚未获得预算或真实实验授权。
准备Gate为D9_CONTINUATION_BUDGET_REVISION_READY_FOR_APPROVAL，不等于模型实验PASS。

'''+binding+f'''
## Scope and new authorization

- Parent Run：`{manifest['parent_run_id']}`；原20个任务和全部历史结果保持不变。
- Parent Manifest SHA：`{manifest['parent_manifest_sha256']}`。
- 新Run候选：`{manifest['new_run_id']}`。
- 新私有输出候选：`{manifest['output_directory']}/`，未创建。
- 新提案授权引用：`{manifest['proposed_authorization_reference']}`，未领取授权。
- 新提案Nonce：`{manifest['proposed_authorization_nonce']}`，未领取/消费，不能使用旧Nonce。
- 后续审批须绑定届时完整交付HEAD、上述Manifest SHA及本次最小预检增量。

'''+'''
仅覆盖原48清单第21–48项，共28个未开始Source的任务。Task21以前只有预检，Source为0。
全部TaskSpec/Prompt/Fixture/Fault/Verifier Hash、Template/Domain、worker-0绑定、
模型生成参数、Checkpoint采样和动作顺序保持原样；不重跑完成20任务，不替换/增加任务。

## Proposed minimum increment — not yet approved

| Preflight | Original total | Consumed | Proposed increment | Revised total | Continuation allowance |
| --- | ---: | ---: | ---: | ---: | ---: |
| SSH | 57 | 26 | 2 | 59 | 33 |
| GET | 48 | 20 | 0 | 48 | 28 |
| Full preparations | 8 | 4 | 1 | 9 | 5 |
| Weight bytes | 131,052,403,056 | 65,526,201,528 | 16,381,550,382 | 147,433,953,438 | 81,907,751,910 |

保持原每epoch最多6任务，五epoch分别6/6/6/6/4任务；5次完整身份准备、28次刷新、
28次认证GET，共33 SSH。不额外提供NTP/Chrony、软件metadata或健康探测额度，网络自动重试0。
身份或服务异常时不能借剩余额度自动补试或切换Worker。

## Unchanged execution budget and full pairing

原执行总上限仍630请求/1,630,120 Joint Tokens/531工具/129,600 Agent秒。
已实际消耗206/524,258/167/409.501678；父失败账本仍保留28/150,000/34/2,700未用预留。
二者严格区分，历史预留不释放、不计作实际、不挪入新授权。
拟议Continuation Limit为396请求/955,862 Tokens/330工具/126,490 Agent秒，
活动cohort壁钟258,574秒；旧Actual+旧Reserved+新Limit不超过原执行上限。

每任务开始前完整预留28请求/150,000 Tokens/34工具/2,700秒的配对组上界。
完成后只按本任务实际用量结算，释放本任务未用部分，继续尝试下一原序任务。
初始最坏容量6组不是任务数限制；最多仍可尝试28个Source，但不承诺28任务/CP都完成。
额度无法容纳下一完整组时，在开始该任务之前正常停止，未执行动作Y=null。

Source原子预算3请求/27,648 Tokens/6工具/3steps/180秒；Source+每动作累计上限
10请求/50,000 Tokens/12工具/10steps/900秒。Source成本只记一次，每动作独立账本，
独立Restore并继承相同Source后剩余预算，不重置计数。

## Mandatory admission and stop conditions

必须使用separated_identity_time_evidence_v2，拒绝旧V1自动升级。
Boot ID、worker PID及启动时间/ticks、远端和本地Monotonic、UTC Offset Interval、
Uncertainty、Challenge Nonce、严格TLS/CA/peer和权重Hash均须可验证。
时序不可证明时CLOCK_ORDER_UNVERIFIABLE；保留600秒新鲜度、3600秒寿命、至少3000秒余量。
不得使用固定2.14秒容差、文件mtime代替事件时间或绕过生产准入。

身份/授权/Nonce/预算或Usage完整性/六Hash或隔离/证据写入/资源释放异常立即停止，
原始证据保留，不自动重试。普通可验证任务失败可继续；NA、Safety Veto、基础设施删失分开保留。
RETRY沿用公开适用性、安全、幂等和ReplayGuard，不因样本少而放宽。

若后续明确批准，可在批准范围与硬预算内自动执行全部合法分支，无需逐任务或逐动作审批。
本轮生成器只有离线模式；此Manifest不是grant，不应把旧48任务入口改参数或临时循环绕过准入。
正式执行仍须由生产准入消费新授权，核对审批HEAD/Manifest/Code Hash及真实身份门禁。

禁止增加模型请求/Tokens/工具或任务上限、切换Worker、改服务/模型/GPU、重跑原20任务或训练。
Runtime vLLM仍UNKNOWN，research_dataset_eligible=false；未获得正式研究数据资格。
本轮SSH/GET/Qwen/GPU/权重扫描/Source/Restore/干预均0，未创建新Run或领取Nonce。
完成本申请后停止，等待用户明确批准；当前没有真实续批权限。
'''
    domains = dict(Counter(r['domain'] for r in manifest['remaining_tasks']))
    report = '''# P2-D9.2 Continuation28 minimum budget revision report

Final status: D9_CONTINUATION_BUDGET_REVISION_READY_FOR_APPROVAL。
仅离线计算、执行规范准备及Mock预算校验；预算修订尚未批准，真实续批未授权。

'''+binding+'''
## Historical boundary and exact residual scope

基线747af8bde4e16dc18b4269cc8668f1e298a72c25，分支exp/p2-d9-expansion-48。
继承D9.1冻结时钟合同及其245项离线验收，不修改任何D9/D9.1源文件或历史提案。
新代码位于独立risk_agent_d92命名空间，避免改变其旧依赖闭包。
剩余28行直接复用原第21–48项，20∪28=48，无重复/遗漏；Domain分布为
'''+json.dumps(domains,ensure_ascii=False)+'''。
TaskSpec/Prompt/Fixture/Fault/Verifier、Source顺序、worker-0、模型配置和采样协议不变。

## Minimum preflight arithmetic

原上限57 SSH、48 GET、8 preparations、131,052,403,056 bytes；
已用26、20、4、65,526,201,528；原剩31、28、4、65,526,201,528。
ceil(28/6)=5个新epoch，需28 refresh+5 prepare=33 SSH、28 GET、5 preparations、
5×16,381,550,382=81,907,751,910 bytes。
最小增量max(0,Consumed+Required−Original)为2、0、1、16,381,550,382。
修订后总上限为59 SSH、48 GET、9 preparations、147,433,953,438 bytes；
减去旧消耗后新Allowance恰好33、28、5、81,907,751,910。
任一正增量再减少1单位，至少一个必要预检无法容纳；没有额外探测/重试余量。
这里仅计算权重读取，当前没有扫描或访问远端权重。

## Cross-Run execution accounting

| Axis | Original total | Actual | Historical Reserved | Available unreserved | Continuation Limit |
| --- | ---: | ---: | ---: | ---: | ---: |
| Requests | 630 | 206 | 28 | 396 | 396 |
| Joint Tokens | 1,630,120 | 524,258 | 150,000 | 955,862 | 955,862 |
| Tool attempts | 531 | 167 | 34 | 330 | 330 |
| Agent seconds | 129,600 | 409.501678 | 2,700 | 126,490.498322 | 126,490 |

未扣Reserved的可用量为424请求/1,105,862 Tokens/364工具/129,190.498322秒，
但不能将旧Reserved释放给新批次，因此采用表中较严格的Continuation Limit。
Source实际32请求/67,642 Tokens/32工具，分支实际174/456,616/135，二者之和等于Actual。
父历史预留永不计作Actual，也不在本阶段释放。无任何执行预算增量。
累计活动Run壁钟仍259,200秒；旧625.495521秒后，新批上限向下取整258,574秒。
新授权不复活旧会话，也不把离线开发时段当模型/Agent执行消耗。

## Dynamic complete-pair admission

每次Source之前先预留完整组28/150,000/34/2,700，结束后按实际结算该组。
保留审计claim，只释放新任务预留和实际消耗之差，不操作旧父账本。
955,862 Tokens可支持6个最坏组，这只表示额度容量，不能据此把任务数设成6。
任务仍按原序最多28个；实际用量较低时可继续，直到下一完整组无法预留。
这是有条件的预算覆盖，不保证有效CP数量、全部28完成或身份预检一定通过。
不可先开始任务再因为cohort配额不足而只跑部分动作；局部任务预算耗尽仍按原定义保留结果。

## Identity and qualification

保留完整时间v2合同、原严格TLS/身份/权重Hash/SafetyGuard/ReplayGuard/Verifier。
旧V1不能升级；关键字段不可验证立即fail-closed，不调时间容差、不弱化身份或有效期。
模型、Fault、基础工具和生成参数不变。研究资格false，Runtime vLLM UNKNOWN。
当前是审批用执行规范，不是实时服务健康证明或已经领取的授权。

## Tests, preservation and delivery

专项测试记录见本阶段离线验收收据；测试包括最小增量、删除任一增量后的不足、
跨Run执行上限不变、原28行/次序/绑定、完整组预留及新任务结算释放、
低实际成本可超过6组直至28、高成本在下一组前停止、历史预留不动、旧v2时钟冻结继承。
所有预算执行仅用独立临时Mock账本，不是正式Source/Restore/干预或生产Nonce领取。
compileall、diff检查、提案复算和敏感值检查作为交付Gate。
本轮不重复全仓模型/特征/历史轨迹审计，不运行真实服务预检。

生成四项交付：budget_revision_v2.yaml、manifest_v2.json、authorization_request_v2.md及本报告。
真实Run未创建、Nonce未领取，实验网络请求0。历史2,355产物成员和原20任务标签不变。
测试通过后提交当前实验分支并Push；完整交付HEAD由最终回复给出，非main合并。
停止等待一次明确的预算修订及真实续批授权，不将此准备任务解释为批准。
'''
    return request,report


def main() -> None:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--code-freeze-commit',required=True)
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    require(len(args.code_freeze_commit)==40 and all(c in '0123456789abcdef' for c in args.code_freeze_commit),
            'FULL_CODE_COMMIT_REQUIRED')
    for name,digest in dependencies(ROOT).items():
        stored=subprocess.run(['git','show',args.code_freeze_commit+':'+name],cwd=ROOT,check=True,capture_output=True).stdout
        require(hashlib.sha256(stored).hexdigest()==digest,'CODE_FREEZE_CHANGED:'+name)
        if name.startswith('src/risk_agent_d91/') or name in (TIME_SCHEMA,TIME_PROTOCOL):
            inherited=subprocess.run(['git','show',CLOCK_COMMIT+':'+name],cwd=ROOT,check=True,capture_output=True).stdout
            require(hashlib.sha256(inherited).hexdigest()==digest,'INHERITED_TIME_FREEZE_CHANGED:'+name)
    target=ROOT/MANIFEST_PATH
    nonce=json.loads(target.read_text())['proposed_authorization_nonce'] if args.check else secrets.token_hex(32)
    manifest,budget=proposal(ROOT,code_commit=args.code_freeze_commit,nonce=nonce)
    data=(json.dumps(manifest,indent=2)+'\n').encode()
    digest=hashlib.sha256(data).hexdigest()
    request,report=documents(manifest,budget,digest)
    outputs={target:data,ROOT/BUDGET_PATH:yaml.safe_dump(budget,sort_keys=False).encode(),
             ROOT/REQUEST_PATH:request.encode(),ROOT/REPORT_PATH:report.encode()}
    if not args.check:
        require(not any(path.exists() for path in outputs),'PROPOSAL_EXISTS_DO_NOT_OVERWRITE')
    for path,value in outputs.items():
        if args.check:require(path.read_bytes()==value,'D92_PROPOSAL_DRIFT:'+str(path))
        else:
            with path.open('xb') as stream:stream.write(value)
    print(json.dumps(dict(status=STATE,manifest_sha256=digest,remaining_tasks=28,approved=False,
                         actual_network_operations=0,experiment_Run_created=False,nonce_claimed=False)))


if __name__=='__main__':main()
