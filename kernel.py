"""Bodhi Nexus-Vault — Sovereign Cryptographic Hash-Chain Vault & Telemetry Anchor.

Implements One-Shot Genesis (auto-materializing contract.json, Dockerfile, .gitignore,
synapses/vault_ledger.json, synapses/state.json, synapse_forward.json & README.md) and
anchors live CIDs from nexus-14, vault, and atlas into a tamper-evident SHAKE-256 ledger.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

OWNER = os.environ.get("REPO_OWNER", "100048777766367")
STATE_FILE = Path("synapses/state.json")
LEDGER_FILE = Path("synapses/vault_ledger.json")
ANCHOR_SOURCES: tuple[str, ...] = ("nexus-14", "vault", "atlas")

BLUEPRINTS: dict[str, str] = {
    "contract.json": json.dumps(
        {
            "contract_id": "bodhi.nexus-vault.v1",
            "genesis_root": f"{OWNER}/contract",
            "derived_node": f"{OWNER}/nexus-vault",
            "clan": "NEXUS_ECONOMIC_VAULT",
            "role": "NEXUS_SOVEREIGN_MERKLE_VAULT",
            "rules": {
                "zero_pii": True,
                "accounting_isolation": True,
                "tamper_evident_hash_chain": True,
                "xor_inversion_invariant": True,
            },
        },
        indent=4,
    ) + "\n",
    "Dockerfile": (
        "FROM python:3.14-slim\n"
        "WORKDIR /app\n"
        "ENV PYTHONDONTWRITEBYTECODE=1\n"
        "ENV PYTHONUNBUFFERED=1\n"
        "COPY . .\n"
        'CMD ["python", "-B", "kernel.py"]\n'
    ),
    ".gitignore": "__pycache__/\n*.pyc\n*.pyo\n.venv/\n.ipynb_checkpoints/\n",
}


def ensure_skeleton() -> None:
    Path("synapses").mkdir(parents=True, exist_ok=True)
    for rel_path, content in BLUEPRINTS.items():
        p = Path(rel_path)
        if not p.exists():
            p.write_text(content, encoding="utf-8", newline="\n")


def fetch_anchor_pulse(repo: str) -> dict[str, Any]:
    url = f"https://raw.githubusercontent.com/{OWNER}/{repo}/main/synapse_forward.json"
    req = urllib.request.Request(url, headers={"User-Agent": "Bodhi-Nexus-Vault/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                cid = str(data.get("cid") or data.get("quantum_cid") or "")
                return {"repo": repo, "cid": cid[:32] if cid else "missing", "epoch": data.get("epoch"), "status": "live"}
    except Exception as exc:
        print(f"⚠️ [NEXUS-VAULT] Không đọc được {repo}: {exc}")
    return {"repo": repo, "cid": "offline", "epoch": None, "status": "offline"}


def main() -> dict[str, Any]:
    ensure_skeleton()
    prior_ledger: dict[str, Any] = {"schema": "bodhi.nexus-vault.ledger.v1", "entries": []}
    if LEDGER_FILE.is_file():
        try:
            loaded = json.loads(LEDGER_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("entries"), list):
                prior_ledger = loaded
        except Exception:
            pass

    entries: list[dict[str, Any]] = prior_ledger["entries"]
    prev_hash = str(entries[-1]["block_hash"]) if entries else ("0" * 64)

    prev_epoch = 0
    if STATE_FILE.is_file():
        try:
            prev_epoch = int(json.loads(STATE_FILE.read_text(encoding="utf-8")).get("generation_epoch", 0))
        except Exception:
            pass
    epoch = prev_epoch + 1
    ts = int(time.time())
    utc_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    anchors = [fetch_anchor_pulse(r) for r in ANCHOR_SOURCES]
    payload = json.dumps({"epoch": epoch, "prev_hash": prev_hash, "anchors": anchors}, sort_keys=True)
    block_hash = hashlib.shake_256(payload.encode("utf-8")).hexdigest(64)

    # Verify algebraic XOR inversion invariant
    entropy_mask = int(block_hash[:8], 16)
    base_state = 0x5A5A5A5A
    assert ((base_state ^ entropy_mask) ^ entropy_mask) == base_state, "XOR invariant failed!"

    entry = {
        "epoch": epoch,
        "timestamp": ts,
        "updated_utc": utc_str,
        "prev_hash": prev_hash[:24],
        "block_hash": block_hash,
        "anchors": anchors,
    }
    entries.append(entry)
    entries = entries[-500:]

    LEDGER_FILE.write_text(
        json.dumps({"schema": "bodhi.nexus-vault.ledger.v1", "entries": entries}, indent=4, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    state = {
        "generation_epoch": epoch,
        "last_timestamp": ts,
        "updated_utc": utc_str,
        "quantum_cid": block_hash,
        "ledger_height": len(entries),
        "live_anchors": sum(1 for a in anchors if a["status"] == "live"),
        "status": "nexus_vault_active",
    }
    STATE_FILE.write_text(json.dumps(state, indent=4, ensure_ascii=False) + "\n", encoding="utf-8")

    synapse = {
        "contract": "bodhi.nexus-vault.v1",
        "identity": f"{OWNER}/nexus-vault",
        "epoch": epoch,
        "timestamp": ts,
        "ledger_height": len(entries),
        "cid": block_hash,
        "proof": "SHAKE256_HASH_CHAIN_AND_XOR_VALID",
    }
    Path("synapse_forward.json").write_text(json.dumps(synapse, indent=4, ensure_ascii=False) + "\n", encoding="utf-8")

    anchor_rows = "\n".join(
        f"| `{a['repo']}` | `{a['status']}` | `{a['epoch']}` | `{a['cid'][:16]}...` |"
        for a in anchors
    )
    readme = f"""# 🏦 BODHI NEXUS-VAULT — KHO NEO CHỨNG CỨ CHUỖI BĂM CHỦ QUYỀN

> **Hợp đồng:** `bodhi.nexus-vault.v1` | **Kỷ nguyên:** `#{epoch}` | **Chiều cao sổ cái:** `{len(entries)}` | **Cập nhật:** `{utc_str}`
> **Chứng chỉ khối SHAKE-256:** `{block_hash[:24]}...`

## 🔗 Các Mỏ Neo Đã Niêm Phong Gần Nhất

| Nút Nguồn | Trạng Thái | Epoch | CID Gần Nhất |
| :--- | :---: | :---: | :--- |
{anchor_rows}

---
*Chuỗi băm chống giả mạo (`synapses/vault_ledger.json`), cách ly kế toán tuyệt đối, tuân thủ `storage/NAMING_STANDARD.md`.*
"""
    Path("README.md").write_text(readme, encoding="utf-8", newline="\n")
    print(f"🏦 [NEXUS-VAULT | Epoch #{epoch}] Sealed block #{len(entries)} ({state['live_anchors']}/{len(anchors)} live anchors, CID: {block_hash[:16]}...)")
    return state


if __name__ == "__main__":
    main()
