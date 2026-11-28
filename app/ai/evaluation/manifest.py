import hashlib
import json

from app.ai.transfer.schemas import TransferDecision
from app.ai.transfer.service import PROMPT
from app.core.clock import vntime_now
from .transfer_cases import transfer_cases, VERSION


def transfer_manifest():
    def digest(value):
        return hashlib.sha256(value.encode()).hexdigest()

    return {
        "scored_at": vntime_now().isoformat(),
        "scenario_version": VERSION,
        "scenario_sha256": digest(json.dumps(transfer_cases(), sort_keys=True)),
        "prompt_sha256": digest(PROMPT.read_text(encoding="utf8")),
        "output_schema_sha256": digest(
            json.dumps(TransferDecision.model_json_schema(), sort_keys=True)
        ),
    }
