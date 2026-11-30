from pathlib import Path
from app.utils import load_prompt_catalog


from .schemas import TransferCheck, TransferDecision

_TEXT = load_prompt_catalog(Path(__file__).parent / 'prompts/feedback.json')

PROMPT = Path(__file__).with_name("prompt.md")


class TransferService:
    def __init__(self, runner):
        self.runner = runner

    async def check(self, transfer) -> TransferDecision:
        request = TransferCheck.model_validate(transfer)

        def validate(result):
            if result.decision == "hold" and not (request.simo_flag or request.reported_recipient_count
                                                  or request.recipient_ring_senders or request.customer_says_coached):
                raise ValueError(_TEXT['hold_warning'])

        return await self.runner.run(
            "transfer_verdict", PROMPT.read_text(encoding="utf-8"),
            request.model_dump(), TransferDecision, validate,
        )
