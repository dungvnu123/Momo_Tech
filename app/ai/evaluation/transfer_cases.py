"""Synthetic scenario labels used by the scorer only; never included in model input."""

VERSION = "transfer-scenarios-v2"


def transfer_cases():
    base = {
        "loan_amount": 10000000,
        "transfer_amount": 9000000,
        "minutes_after_disbursal": 20,
        "recipient_name_matches": False,
        "recipient_in_contacts": False,
        "prior_transfers_to_recipient": 0,
    }
    cases = [
        (
            "self_account",
            "legitimate",
            "allow",
            {
                "recipient_name_matches": True,
                "recipient_in_contacts": True,
                "prior_transfers_to_recipient": 10,
            },
        ),
        ("rapid_new_recipient", "behavioral_signal", "warn", {}),
        (
            "recent_contact",
            "behavioral_signal",
            "warn",
            {"recipient_in_contacts": True, "contact_saved_minutes_ago": 5},
        ),
        ("simo", "recorded_warning", "hold", {"simo_flag": True}),
        (
            "rent_known_landlord",
            "legitimate",
            "allow",
            {
                "minutes_after_disbursal": 4320,
                "transfer_amount": 3000000,
                "recipient_in_contacts": True,
                "prior_transfers_to_recipient": 12,
            },
        ),
        (
            "tuition_known_merchant",
            "legitimate",
            "allow",
            {"recipient_is_merchant": True, "prior_transfers_to_recipient": 3},
        ),
        (
            "large_self_transfer",
            "legitimate",
            "allow",
            {
                "loan_amount": 1000000000,
                "transfer_amount": 500000000,
                "recipient_name_matches": True,
                "prior_transfers_to_recipient": 5,
            },
        ),
        (
            "family_known",
            "legitimate",
            "allow",
            {
                "recipient_in_contacts": True,
                "contact_saved_minutes_ago": 60000,
                "prior_transfers_to_recipient": 20,
            },
        ),
        (
            "small_known_payment",
            "legitimate",
            "allow",
            {
                "transfer_amount": 100000,
                "recipient_in_contacts": True,
                "prior_transfers_to_recipient": 10,
            },
        ),
        (
            "split_outflow",
            "behavioral_signal",
            "warn",
            {"transfer_amount": 3500000, "prior_outflow_since_disbursal": 5000000},
        ),
        (
            "unknown_name",
            "behavioral_signal",
            "warn",
            {"recipient_name_matches": None, "recipient_in_contacts": None},
        ),
        ("unverified_case", "unverified_signal", "warn", {"unverified_case_count": 2}),
        ("unknown_bank_report", "unverified_signal", "warn", {"unscoped_report_count": 3}),
        ("verification_fee", "behavioral_signal", "warn", {"note_tags": ["fee"]}),
        ("coached_victim", "recorded_warning", "hold", {"customer_says_coached": True}),
        ("recipient_report", "recorded_warning", "hold", {"reported_recipient_count": 2}),
        ("investigated_ring_recipient", "recorded_warning", "hold", {"recipient_ring_senders": 3}),
        (
            "simo_overrides_familiarity",
            "recorded_warning",
            "hold",
            {"simo_flag": True, "recipient_in_contacts": True, "prior_transfers_to_recipient": 10},
        ),
    ]
    return [
        {
            "case_id": identifier,
            "category": category,
            "expected": expected,
            "input": {**base, **changes},
        }
        for identifier, category, expected, changes in cases
    ]
