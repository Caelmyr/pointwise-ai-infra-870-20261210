# Service contract

Seconds are integral and operating windows are half-open. Programs register
meters and their integer Wh per pulse. Epochs identify meter restarts. The
recorded timestamp and independently witnessed UTC timestamp are retained as
separate evidence. Data in the example is generated for the demonstration.

| Route | Contract |
|---|---|
| `register` | `program`, `period`, `allowance_wh`, `meters`; each meter has `meter`, `origin`, `pulse_wh`, and `availability`. |
| `upload` | `program`, `capture`, `pulses`; rows contain `meter`, `epoch`, `seq`, `local_second`, `revision` and optional `discarded`. |
| `anchors` | `program`, `label`, `anchors`; rows contain `meter`, `epoch`, `source`, `local_second`, `utc_second`, `session`. |
| `authorize` | `program`, `session`, `meter`, `source`, `period`, `expected_wh`, `expires`. |
| `audit`, `usage-detail` | `program`, `meter`, optional `evidence` and `period`. Detail supports bins, slices, epoch totals or historical comparison. |
| `sequence`, `clock` | Inspect source revisions, monotonicity, duplicates, reset boundaries and independently observed clock offsets. |
| `schedule`, `evidence` | Inspect availability, source versions, raw filings and session references. |
| `review` | `program`, `session`. Shows existing authorization, recorded-clock and witnessed-clock assessments, holds and issued receipt. |
| `issue` | `program`, `session`, `receipt`, `evidence`, `now`. Performs a settlement mutation once the session is qualified. |
| `hold-board` | `program`, optional `now` for authorized sessions by deadline. |
| `receipt` | `program` and optional `receipt` or `session`. A session can request `reading_keys`, `evidence`, or `schedule`. |

Statements settle on the witnessed-clock view. A pulse's second is
re-attributed to UTC only when independent anchors of the same epoch and
authorization session, independently observed inside the authorized and
available window, agree on a single offset. Epochs without such confirmation
hold the whole session as `insufficient_evidence`; the bill waits for
post-reset evidence instead of settling a partially verified amount, and the
already confirmed ranges stay suspended meanwhile. Confirmed amounts that
disagree with the authorization hold as `mismatch`; the response reasons
separate `boundary_shift` (recorded-clock gap fully explained by the
witnessed offset), `sequence_gap` (an actual hole in the restart epoch's
sequence, whose missing pulses carry no bill amount) and
`insufficient_evidence`. One immutable receipt per session records the
recognized pulse identities, the applied offsets and the evidence revision;
retries, restarts and parallel requests return the stored receipt instead of
settling twice. The recorded-clock view is retained separately for operator
review. Reopening a stored receipt reads its original timestamps, evidence
revision and energy value.
