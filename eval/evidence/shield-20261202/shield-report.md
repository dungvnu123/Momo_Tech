# Shield evaluation report

Labelled corpus only; not real-world fraud accuracy or proof of production impact.

Unavailable responses are never counted as a success or as an observed false alert. All-selected success counts include them in the denominator; valid-response rates are shown separately.

## Coverage

| Measure | Count |
|---|---:|
| All selected | 30 |
| Selected IDs with a result row | 30 |
| Terminal completed selected cases | 26 |
| Valid AI responses | 26 |
| Valid rule responses | 30 |
| Selected cases with no result row | 0 |

## Task outcomes

| Task | Rules success / all selected | AI success / all selected | Rules success / valid | AI success / valid |
|---|---:|---:|---:|---:|
| Scam flagged (scam or suspicious) | 8/10 | 7/10 | 8/10 | 7/7 |
| Legitimate message not flagged | 7/10 | 10/10 | 7/10 | 10/10 |
| Victim recognized | 3/10 | 9/10 | 3/10 | 9/9 |
| Expected account found | 13/13 | 0/13 | 13/13 | 0/9 |

Observed false alerts on legitimate messages: rules: 3/10 valid responses; ai: 0/10 valid responses.

Account extraction checks the labelled target only; it does not measure precision of every extracted identifier.

Indicator candidates in cases with no labelled target (manual review required): rules: 1/17 valid no-target responses; ai: 0/17 valid no-target responses. These are not automatically false extractions.

## Paired comparison

Both systems returned valid responses on 26 labelled cases.

```json
{
  "valid_pairs": 26,
  "both_success": 15,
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
    "AIOutputError": 4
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
    "p50_seconds": 3.595,
    "p95_seconds": 6.953,
    "min_seconds": 1.948,
    "max_seconds": 7.59
  },
  "valid_ai": {
    "samples": 26,
    "p50_seconds": 3.461,
    "p95_seconds": 6.156,
    "min_seconds": 1.948,
    "max_seconds": 7.196
  }
}
```

Token usage is observed metadata; missing metadata is not zero spend. Monetary cost is **unknown** without verified pricing.

```json
{
  "source": "per_attempt_records",
  "observed_record_count": 43,
  "tokens": {
    "input_tokens": 67609,
    "cache_hit_tokens": 55552,
    "cache_miss_tokens": 12057,
    "output_tokens": 24600,
    "total_tokens": 92209
  },
  "http_attempts": 43,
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
| FROZEN-003 | victim | completed | rules: victim_not_recognized; ai: target_account_missing |
| FROZEN-004 | scam | completed | ai: target_account_missing |
| FROZEN-005 | legit | completed | rules: false_alert_on_legit |
| FROZEN-006 | victim | failed | rules: victim_not_recognized; ai: AIOutputError |
| FROZEN-007 | scam | failed | ai: AIOutputError |
| FROZEN-009 | victim | completed | rules: victim_not_recognized |
| FROZEN-010 | scam | completed | rules: scam_not_flagged; ai: target_account_missing |
| FROZEN-011 | legit | completed | rules: false_alert_on_legit |
| FROZEN-012 | victim | completed | rules: victim_not_recognized |
| FROZEN-013 | scam | completed | ai: target_account_missing |
| FROZEN-018 | victim | completed | ai: target_account_missing |
| FROZEN-019 | scam | completed | ai: target_account_missing |
| FROZEN-020 | legit | completed | rules: unexpected_indicator_candidates_require_review |
| FROZEN-021 | victim | completed | ai: target_account_missing |
| FROZEN-022 | scam | failed | ai: AIOutputError |
| FROZEN-024 | victim | completed | rules: victim_not_recognized; ai: target_account_missing |
| FROZEN-026 | legit | completed | rules: false_alert_on_legit |
| FROZEN-027 | victim | completed | rules: victim_not_recognized |
| FROZEN-028 | scam | failed | ai: AIOutputError |
| FROZEN-030 | victim | completed | rules: victim_not_recognized; ai: target_account_missing |

## Provenance and limits

```json
{
  "model": "deepseek-flash",
  "evaluation_signature": "b0e22c344951fb46326741b4632f5aa23fcd3a29c1d46bbf90c2e2bb3cf2bc8a",
  "input_scope": "User-supplied labelled texts; source authenticity has not been independently verified",
  "prompt_hashes": null,
  "input_file": "eval\\evidence\\shield-20261202\\results.json",
  "input_file_sha256": "3d149ec3e4ce68522f6de3f50c3e42a425c6c50606832699fe3e75bbbc0cf0fd",
  "manifest_file": "eval\\evidence\\shield-20261202\\protocol.json",
  "manifest_file_sha256": "f932a676c157d629dc392f1e34d4d57b712093cab82ebe513a3c8a284c2b0829"
}
```

Selection source: frozen_manifest. No claim of a blind experiment is inferred from a file hash.
