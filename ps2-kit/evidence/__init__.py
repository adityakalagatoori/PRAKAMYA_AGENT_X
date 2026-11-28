"""Tamper-evident decision records for the seller's outgoing messages.

What is recorded
    For every message the seller returns, one record holding: the negotiation id, the round, the message
    type, and for each priced line the sku, qty, unit_price, category, cost, list price, the floor (the
    same formula as my_seller.Seller.floor), the stock figure used, and the results of the margin,
    discount, list-price, quantity and stock checks. An offer records its own lines. An accept records
    the buyer's priced bid it accepted, because the seller's accept message carries no items. A walk-away
    or a plain message records no lines. Each record also stores message_sha256, the SHA-256 of the
    canonical JSON of the full message it describes.

How the records are chained
    Each record stores prev_hash (the hash of the record before it, "00...0" for the first) and hash, the
    SHA-256 of its own canonical JSON body. Editing a record changes its hash, so verification fails at
    that record. Re-computing that record's hash also breaks the prev_hash of the next record, so
    verification fails there too.

How they are checked
    verify.py recomputes the floors, the policy checks and the hash chain from store.csv and policy.json
    only. It does not import my_seller.py or harness.py. A third party with the public policy file and
    the record log can run it without trusting the seller's code. Each failing record is reported, with
    the reason: a broken chain, a recorded value that differs from the recomputed one, or a line that
    breaks the policy.

Limits
    - The record proves what the seller computed and wrote down. It does not prove the seller is honest
      about its code. A seller that writes records that match its own (compliant) numbers still passes.
    - The verifier checks each record against the policy files, not against the buyer's transcript. To
      bind a record to the message that was actually sent, compare its message_sha256 with the hash of
      the message in the transcript. The verifier cannot do this on its own.
    - The chain protects against editing records. It does not protect against deleting the whole log,
      or cutting records off its end: a shortened log still verifies.
    - No signing key is used. Anyone who can write the log can re-compute every hash. Records are not
      authenticated, and nothing says who wrote them.
    - The seller's floor uses float arithmetic and the verifier uses exact fractions. Where the two
      disagree, verification reports a mismatch. The test suite checks that the current store.csv has
      no such case.
    - If the seller raises an exception, no record is written. The harness treats that turn as an
      error message, and the record log does not contain it.
    - The verifier reads store.csv and policy.json at verification time. If those files change after a
      negotiation, the old records are checked against the new files.

Files
    verify.py           independent verifier (stdlib only); also a CLI: python -m evidence.verify LOG.jsonl
    recording_seller.py RecordingSeller: wraps my_seller.Seller, returns its messages unchanged, and records
    test_evidence.py    (in the parent folder) seeds 0-4 run, message equality, verification, tamper test
"""
