# HS300 2005–2017 history audit v4

This report records the isolated completion attempt for Issue #12. The generated
Parquet and CSV snapshot files remain outside the repository.

## Reproduction

The completed snapshot was built from /tmp/hs300-issue12-merge-strict-v4 and
validated with the repository offline builder.

    cd backend
    uv run python ../scripts/merge_hs300_history_sources.py \
      --base /tmp/hs300-issue12-complete-input-v2 \
      --baostock /tmp/hs300_baostock_unknown.csv \
      --yahoo /tmp/yahoo_reconstructed.csv \
      --gaps /tmp/hs300-issue12-complete-snapshot-v2/gaps.csv \
      --output /tmp/hs300-issue12-merge-strict-v4
    uv run python ../scripts/prepare_hs300_history_2005.py \
      --source /tmp/hs300-issue12-merge-strict-v4 \
      --output /tmp/hs300-issue12-final-snapshot-v4

BaoStock rows are accepted only when tradestatus=0 and volume is zero. Two rows
with null volume were rejected and recorded in sources.json, so they remain
unknown. Yahoo
rows are from the Yahoo Finance daily chart endpoint. Yahoo adjusted prices were
converted to the raw Sina price scale using per-security cumulative split factors
derived from overlapping raw Sina rows. Candidate rows passed overlap validation
before this merge. Rows that overlap a BaoStock halt or fail OHLCV validation are
excluded.

The manifest and sources.json bind merged input files to SHA-256 hashes. The v4
snapshot output hashes are daily.parquet `dd3fba3f1409f5dea3362dc69de8798dde9809ae0b6f47e23b4acb0f1b3ba036`,
gaps.csv `091121b71e4dd57b8df33daa22831eb54b9b3ea88f920a4231446c74082fbd89`, and
coverage.csv `5335b150bd640fa17b2655f29093c098b8b5300b5ddba404301c893430a5aa2f`. The raw
Yahoo archive SHA-256 is
9737c231a7fa48201a0879bb4da10ee23b419023e18765bca2e6aa37eba94b54, and its
provenance sidecar SHA-256 is
da8409de349c1fdd229c034c8eec104480d881b0d2ccd44b747085e84318ce39. The raw
BaoStock response CSV SHA-256 is
37fce5b66acabf60bd76ab61cb41e3acf0ffe4278b60e1b108a874a7c505641c.

## Coverage

The v4 panel contains 3,098 sessions, 744 symbols, and 929,400 membership positions.

| Status | Positions |
| --- | ---: |
| Observed | 889,706 |
| Halted | 39,635 |
| Unknown | 59 |

The Yahoo supplement added 322 raw-scale observations after overlap validation.
BaoStock contributed 39,635 explicit halt records. No unknown was labeled halted
without explicit BaoStock status and zero-volume evidence.

## Remaining unknowns

The remaining 59 positions comprise 53 600018.SH:legacy entries before the
2006-10-26 successor listing and three positions each for 600001.SH and
600357.SH on 2009-12-29 through 2009-12-31. Available sources did not yield non-conflicting raw
bars or a distinct halt record for these exact identities. They remain unknown.

The membership series is still marked reconstruction_proxy. Security identity was
split for 600018, while most other historical corporate-action identities remain
unverified. The snapshot is for audit and does not permit return chaining.
