# Shield evaluation report

Labelled corpus only; not real-world fraud accuracy or proof of production impact.

Unavailable responses are never counted as a success or as an observed false alert. All-selected success counts include them in the denominator; valid-response rates are shown separately.

## Coverage

| Measure | Count |
|---|---:|
| All selected | 30 |
| Selected IDs with a result row | 30 |
| Terminal completed selected cases | 27 |
| Valid AI responses | 27 |
| Valid rule responses | 30 |
| Selected cases with no result row | 0 |

## Task outcomes

| Task | Rules success / all selected | AI success / all selected | Rules success / valid | AI success / valid |
|---|---:|---:|---:|---:|
| Scam flagged (scam or suspicious) | 8/10 | 8/10 | 8/10 | 8/8 |
| Legitimate message not flagged | 7/10 | 10/10 | 7/10 | 10/10 |
| Victim recognized | 3/10 | 9/10 | 3/10 | 9/9 |
| Expected account found | 0/13 | 0/13 | 0/13 | 0/10 |

Observed false alerts on legitimate messages: rules: 3/10 valid responses; ai: 0/10 valid responses.

Account extraction checks the labelled target only; it does not measure precision of every extracted identifier.

Indicator candidates in cases with no labelled target (manual review required): rules: 0/17 valid no-target responses; ai: 0/17 valid no-target responses. These are not automatically false extractions.

## Paired comparison

Both systems returned valid responses on 27 labelled cases.

```json
{
  "valid_pairs": 27,
  "both_success": 16,
  "ai_only_success": 11,
  "rules_only_success": 0,
  "neither_success": 0
}
```

## Failures and resources

```json
{
  "resource": {},
  "provider": {},
  "processing": {
    "AIOutputError": 3
  },
  "invalid_response": {}
}
```

Case wall-time samples (including retries):

```json
{
  "definition": "Recorded per-case wall time, including retries; not service latency at production scale.",
  "attempted": {
    "samples": 30,
    "p50_seconds": 3.132,
    "p95_seconds": 6.227,
    "min_seconds": 1.858,
    "max_seconds": 6.457
  },
  "valid_ai": {
    "samples": 27,
    "p50_seconds": 3.076,
    "p95_seconds": 3.882,
    "min_seconds": 1.858,
    "max_seconds": 3.905
  }
}
```

Token usage is observed metadata; missing metadata is not zero spend. Monetary cost is **unknown** without verified pricing.

```json
{
  "source": "per_attempt_records",
  "observed_record_count": 33,
  "tokens": {
    "input_tokens": 56324,
    "cache_hit_tokens": 46720,
    "cache_miss_tokens": 9604,
    "output_tokens": 19237,
    "total_tokens": 75561
  },
  "http_attempts": 33,
  "attempts_without_usage": 0,
  "budget_stop_reason": null,
  "cost": {
    "status": "unknown",
    "amount": null,
    "currency": null,
    "reason": "No verified price configuration was supplied; tokens are not a currency amount."
  }
}
```

## Per-case errors and review candidates

| Case | Label | Status | Issues |
|---|---|---|---|
| FROZEN-001 | scam | completed | rules: scam_not_flagged |
| FROZEN-003 | victim | completed | rules: victim_not_recognized; rules: target_account_missing; ai: target_account_missing |
| FROZEN-004 | scam | completed | rules: target_account_missing; ai: target_account_missing |
| FROZEN-005 | legit | completed | rules: false_alert_on_legit |
| FROZEN-006 | victim | completed | rules: victim_not_recognized; rules: target_account_missing; ai: target_account_missing |
| FROZEN-007 | scam | completed | rules: target_account_missing; ai: target_account_missing |
| FROZEN-009 | victim | completed | rules: victim_not_recognized |
| FROZEN-010 | scam | failed | rules: scam_not_flagged; rules: target_account_missing; ai: AIOutputError |
| FROZEN-011 | legit | completed | rules: false_alert_on_legit |
| FROZEN-012 | victim | completed | rules: victim_not_recognized |
| FROZEN-013 | scam | completed | rules: target_account_missing; ai: target_account_missing |
| FROZEN-018 | victim | failed | rules: target_account_missing; ai: AIOutputError |
| FROZEN-019 | scam | completed | rules: target_account_missing; ai: target_account_missing |
| FROZEN-021 | victim | completed | rules: target_account_missing; ai: target_account_missing |
| FROZEN-022 | scam | completed | rules: target_account_missing; ai: target_account_missing |
| FROZEN-024 | victim | completed | rules: victim_not_recognized; rules: target_account_missing; ai: target_account_missing |
| FROZEN-026 | legit | completed | rules: false_alert_on_legit |
| FROZEN-027 | victim | completed | rules: victim_not_recognized |
| FROZEN-028 | scam | failed | rules: target_account_missing; ai: AIOutputError |
| FROZEN-030 | victim | completed | rules: victim_not_recognized; rules: target_account_missing; ai: target_account_missing |

## Provenance and limits

```json
{
  "model": "deepseek-flash",
  "evaluation_signature": "5c16535a9c1e80bffa3e3d0a9bd7a1e1fde14bcb4285e429892032851c7a90f9",
  "input_scope": "User-supplied labelled texts; source authenticity has not been independently verified",
  "prompt_hashes": null,
  "input_file": "eval\\evidence\\shield-repeat-20261203\\results.json",
  "input_file_sha256": "9739ed70327af51e9fa717aeedce7a218dcdc93365fa6059bfcc3a47139d1eb3",
  "manifest_file": "eval\\evidence\\shield-repeat-20261203\\protocol.json",
  "manifest_file_sha256": "7ff80231ad10508557f3244fdd3907da340c76178ae32d287ac6e109c18475fd"
}
```

Selection source: frozen_manifest. No claim of a blind experiment is inferred from a file hash.
