"""Read the Docker VM kernel config without network or added capabilities."""

import asyncio
import json
import uuid
from pathlib import Path

from harness.code_container import docker_command
from harness.evidence import save

IMAGE = "sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30"
SCRIPT = """import gzip,json,platform
from pathlib import Path
p=Path('/proc/config.gz')
text=gzip.decompress(p.read_bytes()).decode() if p.exists() else ''
keys=['CONFIG_NF_TABLES','CONFIG_NFT_FIB_INET','CONFIG_NFT_FIB_IPV4','CONFIG_NFT_FIB_IPV6','CONFIG_NFT_REDIR','CONFIG_NFT_NAT']
print(json.dumps({'kernel':platform.release(),'config_present':p.exists(),'settings':{k:next((line for line in text.splitlines() if line.startswith(k+'=') or line=='# '+k+' is not set'), 'absent') for k in keys},'harbor_kernel_gate':None if not p.exists() else any(line in ('CONFIG_NFT_FIB_INET=y','CONFIG_NFT_FIB_INET=m') for line in text.splitlines())}))
"""


async def main() -> None:
    ident = uuid.uuid4().hex
    name = f"desktop-harbor-kernel-{ident}"
    path = Path("packages/harness/reports/desktop-harbor-kernel-evidence")
    path.mkdir(mode=0o700, exist_ok=False)
    receipt = {"attempt_id": ident, "name": name, "image": IMAGE}
    save(path / "receipt.json", receipt)
    try:
        receipt["container_id"] = (
            (
                await docker_command(
                    "create",
                    "--pull",
                    "never",
                    "--name",
                    name,
                    "--label",
                    f"desktop.harbor-probe={ident}",
                    "--network",
                    "none",
                    "--user",
                    "1000:1000",
                    "--read-only",
                    "--cap-drop",
                    "ALL",
                    "--security-opt",
                    "no-new-privileges:true",
                    "--memory",
                    "64m",
                    "--memory-swap",
                    "64m",
                    "--cpus",
                    "0.5",
                    "--pids-limit",
                    "16",
                    IMAGE,
                    "python",
                    "-c",
                    SCRIPT,
                )
            )
            .decode()
            .strip()
        )
        save(path / "receipt.json", receipt)
        output = await docker_command("start", "--attach", receipt["container_id"])
        receipt["result"] = json.loads(output)
    finally:
        if "container_id" in receipt:
            await docker_command("rm", "--force", receipt["container_id"])
        receipt["remaining"] = (
            (
                await docker_command(
                    "ps", "-aq", "--filter", f"label=desktop.harbor-probe={ident}"
                )
            )
            .decode()
            .split()
        )
        save(path / "receipt.json", receipt)
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
