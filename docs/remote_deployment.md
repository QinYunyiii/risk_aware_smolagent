# Remote Qwen3-8B Deployment Status

## Current Deployment — 2026-12-02

Deployment ID: `qwen_gpu0_gpu2_20261202_371c187e`. Verified on 2026-12-02 at approximately
15:55 Asia/Shanghai. The user explicitly requested physical GPUs 0 and 2 and confirmed
the original Qwen3-8B model. Both GPUs passed two idle samples and compute-app checks
before launch. Other GPUs and their processes were left untouched.

| Worker | Physical GPU | Remote frontend PID | WSL SSH PID | Local API base URL |
| --- | ---: | ---: | ---: | --- |
| worker-0 | 0 | 419381 | 5479 | `https://localhost:8000/v1` |
| worker-1 | 2 | 419382 | 5480 | `https://localhost:8001/v1` |

Each independent instance uses approximately 21,567 MiB GPU memory. The model is
`Qwen/Qwen3-8B`, loaded from the existing remote
`/mnt/risk-aware-smolagents/remote_models/Qwen3-8B` directory. Runtime versions are
vLLM 0.34.0, PyTorch 2.14.0+cu132 and Transformers 5.22.2.

Both API endpoints passed strict CA/hostname verification with TLS 1.3, unauthenticated
HTTP 401, authenticated `/v1/models` HTTP 200 and one short generation returning
`READY.`. Each successful generation used 17 prompt tokens and 3 completion tokens.
Existing credentials were reused through private configuration and environment variables.

WSL-native TCP forwarding was unstable in the first connectivity round. The active
independent tunnels reuse `windows_tcp_proxy_command` from
`src/risk_agent/monitoring/connection_lifecycle.py`: Windows only relays TCP bytes;
WSL OpenSSH still performs public-key authentication, strict known-host checks and
the explicit loopback LocalForward. `-F /dev/null` isolates historical forwards.
API clients retain strict TLS verification, `trust_env=False` and SDK retries disabled.
Both failed native-forward checks and successful replacement checks are preserved.

The workers and successful tunnels are intentionally left running for use. WSL exit
will close the local tunnels; remote worker processes are independent of those tunnels.
No reboot persistence or automatic reconnection service was installed. These checks
establish deployment connectivity, not long-duration availability or an intervention Gate.

### Ownership and operations for this deployment

- Remote ownership records and logs:
  `/mnt/risk-aware-smolagents/logs/vllm/qwen_gpu0_gpu2_20261202_371c187e/`.
  Each `worker-N.json` records PID, process start ticks, physical GPU, UUID and port.
  Processes carry `RISK_AGENT_DEPLOYMENT_ID` matching this deployment ID.
- Private local records:
  `runs/remote_qwen_deployment/qwen_gpu0_gpu2_20261202_371c187e/`.
  `tunnel_windows_state.json` and `final_local_ownership.json` identify the active
  SSH children; `connectivity_windows/` contains successful request evidence.
- Existing client endpoint configuration already matches these URLs. The frozen
  research configurations and budgets were not changed; the 32-token deployment
  probe is not a research configuration.
- The legacy `manage_remote_vllm.py` state still refers to the historical GPU 0/1
  deployment below. Its commands are **not management commands for this deployment**.
  Before stopping or replacing a current process, revalidate its recorded start ticks,
  command line, deployment marker, GPU and listener ownership. Do not signal a PID
  solely because its number appears in this document.
- No intervention Pilot, formal collection or Gate B was executed or authorized by
  these connectivity checks. Service ownership must be revalidated before those runs.

See the [deployment report](phase2/daily_reports/qwen3_8b_gpu0_gpu2_deployment_20261202.md)
for the failed checks, successful evidence, verification commands and limitations.

## Historical Deployment — 2026-11-19

The following is the retained historical record, last verified on
2026-11-19 17:38:28 Asia/Shanghai (09:38:28 UTC). Its PIDs, leases and management
commands describe that deployment only and must not be assumed current.

### Historical deployment configuration

The user confirmed a time-bounded laboratory reservation for physical GPU 0 and GPU 1. This deployment is an explicit lease override; the project's default policy remains dynamic selection of authorized idle GPUs.

| Worker | Physical GPU | GPU UUID | Remote PID | Remote endpoint | Access |
|---|---:|---|---:|---|---|
| Worker 0 | 0 | `GPU-12e028da-9b7a-d52b-f8b8-44221a0b0160` | 382420 | `127.0.0.1:8000` | local `https://localhost:8000/v1` through SSH tunnel |
| Worker 1 | 1 | `GPU-aec607a6-84e2-0b80-eddd-996bf48c344d` | 382422 | `127.0.0.1:8001` | local `https://localhost:8001/v1` through SSH tunnel |

Both workers are independent Qwen3-8B/vLLM instances with `tensor_parallel_size=1`, bfloat16, Hermes tool parser, TLS and API-key authentication. They use approximately 21,567 MiB per GPU. No process on GPU 2–7 was changed.

The current local forwarding uses two independent SSH ControlMasters so one stalled channel can be rebuilt without sharing state with the other:

| Worker | Local ControlMaster PID | Local port |
|---|---:|---:|
| Worker 0 | 582763 | 8000 |
| Worker 1 | 582789 | 8001 |

### Historical verified checks

- GPU 0 and GPU 1 passed two idle samples and the compute-process check before launch.
- Ports 8000 and 8001 were unoccupied before launch.
- Worker 0 and Worker 1 each returned the configured model from `/v1/models`.
- Both workers completed a real short generation and returned `READY.`.
- Strict CA verification passed for both endpoints.
- Requests without an API key returned HTTP 401.
- Authenticated `/v1/models` requests returned HTTP 200 on both endpoints.
- Repeating `start --gpu-ids 0,1` reported both workers already healthy and created no duplicate processes.
- After splitting the forwards into independent ControlMasters, both local endpoints returned authenticated HTTP 200 in the final parallel check.
- Full local regression after the management-script change: 76 passed; `pip check` and compile checks passed.

### Historical operations

Set the private SSH environment without writing secrets into the repository:

```bash
export RISK_AGENT_SSH_HOST=<configured-host>
export RISK_AGENT_SSH_PORT=4035
export RISK_AGENT_SSH_USER=root
export RISK_AGENT_SSH_KEY="$HOME/.ssh/risk_agent_audit"
```

Status and idempotent lease-pinned start:

```bash
.venv/bin/python scripts/manage_remote_vllm.py status
.venv/bin/python scripts/manage_remote_vllm.py start --gpu-ids 0,1
.venv/bin/python scripts/manage_remote_vllm.py wait-health
```

If only the local tunnel drops, restart the tunnel; this does not reload Qwen or change GPU allocation:

```bash
.venv/bin/python scripts/manage_remote_vllm.py tunnel-start
```

If a ControlMaster still exists but HTTPS forwarding stalls, rebuild only the local forwarding layer:

```bash
.venv/bin/python scripts/manage_remote_vllm.py tunnel-stop
.venv/bin/python scripts/manage_remote_vllm.py tunnel-start
```

At lease expiration, release resources in this order:

```bash
.venv/bin/python scripts/manage_remote_vllm.py tunnel-stop
.venv/bin/python scripts/manage_remote_vllm.py stop
.venv/bin/python scripts/manage_remote_vllm.py status
```

`stop` validates the recorded PID and command line before sending TERM. It does not terminate unrecognized processes.

### Historical persistence boundary

- The two vLLM workers use `nohup` and survive the SSH session or local WSL tunnel closing.
- The SSH entry showed intermittent handshake and forwarding stalls during deployment. The two independent local tunnels may need reconnection when SSH is unstable or WSL restarts; reconnecting them does not reload the model.
- No remote systemd/supervisor auto-start service was installed. A remote container/host reboot or process crash will require the idempotent `start --gpu-ids 0,1` and `wait-health` sequence.
- The reservation end time was not provided. The user must stop the workers when the approved usage window ends.
- API keys and TLS private keys remain in private configuration and are not recorded here or in ordinary logs.
