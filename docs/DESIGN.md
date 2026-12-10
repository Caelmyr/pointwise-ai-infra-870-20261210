# Design

Source captures use meter, restart epoch and pulse sequence coordinates. The ledger projects selected pulses onto authorized operating windows using the observed clock and exact watt-hours. Independent clock evidence can show drift, disagreement and measured coverage. The release operation uses the authorization's terms and a current evidence revision and records one immutable receipt per session. SQLite keeps original captures, clocks, holds and settlement history.

| Component | Responsibility |
|---|---|
| `charge_schedule` | Register observed meter availability and metering factors |
| `pulse_feed` | Select versioned pulse reports and inspect sequence evidence |
| `time_witness` | Quantify independent clock evidence and source disagreement |
| `usage_ledger` | Calculate recorded-clock usage and exact deviations |
| `night_storage` | Persist captures and authorization provenance |
| `charge_statement` | Check issue eligibility and snapshot final receipt |
| `night_register` | Operate overnight charging decisions from JSON endpoints |
