from time import perf_counter
from .transfer_cases import transfer_cases


async def evaluate_transfers(service):
    transfer_results = []
    for item in transfer_cases():
        started = perf_counter()
        record = {k: item[k] for k in ("case_id", "category", "expected")}
        try:
            actual = await service.check_transfer(item["input"])
            record.update(
                actual=actual.decision,
                correct=actual.decision == item["expected"],
                reasons=actual.reasons,
                advice=actual.advice,
                model_confidence=actual.confidence,
            )
        except Exception as error:
            record.update(correct=False, error=type(error).__name__)
        record["elapsed_seconds"] = round(perf_counter() - started, 6)
        transfer_results.append(record)
    return transfer_results
