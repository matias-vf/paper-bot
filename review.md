# Bot review

Generated 2026-12-03 12:16 UTC from 10 closed trades. Equity 130.65 USD (start 110.00).

## Actions taken

- none

Paused strategies: none. Risk scale: normal.

## What went well and what went badly

### By strategy

| | trades | won | total R | avg R | P&L USD |
| --- | --- | --- | --- | --- | --- |
| breakdown_short | 3 | 3 | +4.03 | +1.34 | +9.06 |
| crypto_short | 2 | 2 | +3.00 | +1.50 | +6.73 |
| ema_trend | 2 | 2 | +2.12 | +1.06 | +3.71 |
| rsi_reversion | 2 | 2 | +1.43 | +0.71 | +0.70 |
| stock | 1 | 1 | +0.48 | +0.48 | +0.45 |

### By exit

| | trades | won | total R | avg R | P&L USD |
| --- | --- | --- | --- | --- | --- |
| flat by close | 1 | 1 | +0.48 | +0.48 | +0.45 |
| max hold (48h) | 2 | 2 | +2.12 | +1.06 | +3.71 |
| target | 7 | 7 | +8.46 | +1.21 | +16.49 |

### By symbol

| | trades | won | total R | avg R | P&L USD |
| --- | --- | --- | --- | --- | --- |
| BTC-USD | 3 | 3 | +4.03 | +1.34 | +9.06 |
| CL=F | 1 | 1 | +0.92 | +0.92 | +0.52 |
| ETH-USD | 2 | 2 | +3.00 | +1.50 | +6.73 |
| EURUSD=X | 1 | 1 | +0.51 | +0.51 | +0.18 |
| MSFT | 1 | 1 | +0.48 | +0.48 | +0.45 |
| XLE | 2 | 2 | +2.12 | +1.06 | +3.71 |

### By entry hour (New York)

| | trades | won | total R | avg R | P&L USD |
| --- | --- | --- | --- | --- | --- |
| 00h | 1 | 1 | +0.32 | +0.32 | +0.82 |
| 01h | 1 | 1 | +1.60 | +1.60 | +4.06 |
| 09h | 2 | 2 | +1.41 | +0.70 | +0.98 |
| 10h | 1 | 1 | +1.96 | +1.96 | +3.50 |
| 12h | 1 | 1 | +0.51 | +0.51 | +0.18 |
| 14h | 1 | 1 | +0.16 | +0.16 | +0.21 |
| 16h | 1 | 1 | +1.50 | +1.50 | +3.41 |
| 17h | 1 | 1 | +2.10 | +2.10 | +4.18 |
| 22h | 1 | 1 | +1.50 | +1.50 | +3.31 |

## Best and worst trades

| trade | R | exit | why it was taken |
| --- | --- | --- | --- |
| BTC-USD 2026-12-02 17:00 ET | +2.10 | target | breakdown_short {"n": 24, "rr": 2} (APPROVED, c25b478b8c442f10) on the 1h close 59094.9688 |
| XLE 2026-11-30 10:31 ET | +1.96 | max hold (48h) | ema_trend {"fast": 10, "rr": 3, "side": 1, "slow": 50} (APPROVED, 135be6f140edcdf6) on the 1h close 62.2700 |
| BTC-USD 2026-12-03 01:10 ET | +1.60 | target | breakdown_short {"n": 24, "rr": 2} (APPROVED, c25b478b8c442f10) on the 1h close 56732.4883 |
| XLE 2026-11-27 14:01 ET | +0.16 | max hold (48h) | ema_trend {"fast": 10, "rr": 3, "side": 1, "slow": 50} (APPROVED, 135be6f140edcdf6) on the 1h close 61.8400 |
| BTC-USD 2026-12-03 00:52 ET | +0.32 | target | breakdown_short {"n": 24, "rr": 2} (APPROVED, c25b478b8c442f10) on the 1h close 58611.3711 |
| MSFT 2026-11-13 09:56 ET | +0.48 | flat by close | (not recorded) |

## How to read this

- R = profit divided by the money risked (entry to stop). +2R hit the target, -1R hit the stop.
- A strategy needs dozens of trades before its average R means much; until then treat these as a diary.
- To resume a paused strategy, remove it from `paused` in overrides.json.
