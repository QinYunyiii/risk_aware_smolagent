# P2-D9.2 Continuation28 minimum budget revision report

Final status: D9_CONTINUATION_BUDGET_REVISION_READY_FOR_APPROVAL。
仅离线计算、执行规范准备及Mock预算校验；预算修订尚未批准，真实续批未授权。

Revision code freeze：`c36a604b07c518df362dd2c6c4a38741345b5c26`。
Clock code freeze：`c46cf64e37af5e4eb913fb1614f6bafa3337d217`。
Manifest SHA-256：`b15f8c87ecd3283db83ad4cb1a91085c14f46cff463468dcdac3c80959e83bec`。

## Historical boundary and exact residual scope

基线747af8bde4e16dc18b4269cc8668f1e298a72c25，分支exp/p2-d9-expansion-48。
继承D9.1冻结时钟合同及其245项离线验收，不修改任何D9/D9.1源文件或历史提案。
新代码位于独立risk_agent_d92命名空间，避免改变其旧依赖闭包。
剩余28行直接复用原第21–48项，20∪28=48，无重复/遗漏；Domain分布为
{"data_analysis": 7, "file_retrieval": 7, "api_workflow": 8, "calculation_logic": 6}。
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
