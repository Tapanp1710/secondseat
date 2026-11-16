# Sunday: capacity and cost analysis

**Measured** = run on this machine on 2026-11-16 (Intel i5-1135G7, 4 cores / 8 threads, Postgres 17 in Docker on the same
laptop, one uvicorn process). **Estimated** = derived from measurements plus stated assumptions. No hosted environment
was load-tested; the hosted numbers below are estimates and must be confirmed during validation. Unit tests say nothing
about capacity and are not used here.

## 1. Measurements
`scripts/load_test_sunday.py` (synthetic accounts; mix: 45% typed counter statements re-analysed like live speech, 30%
reads, 10% ask, 10% notifications, 5% analytics; every 6 statements a negotiation whose decision is confirmed).
The API's per-user limits stayed on (typed statements 240/min per user); only two demo accounts exist, so throttled
requests are counted separately and excluded from latency.

| Concurrent users | Requests/s | Errors | p50 / p95 statement (ms) | p50 / p95 ask (ms) | p50 / p95 confirm (ms) | p50 / p95 analytics (ms) |
|---|---|---|---|---|---|---|
| 10 | 33.8 | 0 | 225 / 422 | 152 / 263 | 267 / 378 | 243 / 363 |
| 40 | 37.4 | 0 | 915 / 1833 | 511 / 1024 | 967 / 1148 | 603 / 1132 |

Throughput is flat from 10 to 40 users, and latency grows: a single process with a 5+2 connection pool is the bottleneck
(requests queue for a connection). Other measured costs:
- Speaker verification: **6.7 ms** of one core per 2.5 s speech segment (numpy MFCC/VQ).
- Storage, from the live tables after the test suites (`pg_total_relation_size`/rows, includes indexes): utterance ≈ 440 B,
  decision ≈ 1.5 KB, order ≈ 1.1 KB + 0.6 KB/line, ledger row ≈ 0.6 KB, memory ≈ 1.9 KB, job ≈ 0.7 KB,
  notification ≈ 0.9 KB. One negotiated counter sale (≈ 6 statements, decision + events, order, ledger, ~3 jobs, ~1–2
  memories) ≈ **12–15 KB**.

## 2. Assumptions for a "busy kirana"
| Quantity | Assumption |
|---|---|
| Counter negotiations captured | 150 / day (12 opening hours) |
| Speech sent to STT | VAD sends speech only: ~6 turns × 2.5 s ≈ 15 s per negotiation → **≈ 38 min of audio / day** |
| STT requests | one per final segment: **≈ 900 / day** |
| Concurrent live streams per shop | 1 (one counter); peak 2 |
| Upload bandwidth per live stream | 16 kHz × 16-bit mono PCM, 500 ms chunks ≈ 32 KB/s ≈ 0.26 Mbit/s while capturing (VAD gate drops silence) |
| Asks + page views | ~200 API requests / hour while open |
| WovenWhale | 2 meetings/day × 30 min audio |

## 3. Load at 10 / 100 / 1,000 businesses (estimated)
| | 10 | 100 | 1,000 |
|---|---|---|---|
| Peak concurrent live streams | ~10–15 | ~100–150 | ~1,000–1,500 |
| Peak chunk requests/s (2 per stream) | ~30 | ~300 | ~3,000 |
| STT requests/day | ~9,000 | ~90,000 | ~900,000 |
| Audio sent to STT/day | ~6.5 h | ~65 h | ~650 h |
| API requests/s (non-audio, peak) | ~1 | ~6 | ~60 |
| New data/day (counter, ≈ 15 KB/sale) | ~23 MB | ~225 MB | ~2.3 GB |
| Data/year (no retention) | ~8 GB | ~80 GB | ~800 GB |
| Background jobs/day (≈ 3 per sale + scans) | ~5,000 | ~50,000 | ~500,000 |
| Upload bandwidth at peak | ~4 Mbit/s | ~40 Mbit/s | ~400 Mbit/s |

What it means for hosting:
- **10 businesses**: a Render free instance is NOT enough for live audio at this concurrency. The audio path is ~2
  small HTTP requests per second per stream plus 6.7 ms of voice matching per segment; on a 0.1-CPU free instance
  (`LIVE_MAX_STREAMS=4` in the production template) about 4 concurrent streams is the safe ceiling (estimate). Use one
  small paid instance (≈ 0.5–1 CPU) with `LIVE_MAX_STREAMS` ≈ 20, or several shops in sequence. Supabase free (500 MB)
  fills in ~3 weeks at 10 busy shops without retention: use the paid tier or set `SUNDAY_TRANSCRIPT_RETENTION_DAYS`.
- **100 businesses**: 300 chunk requests/s exceeds one process (measured ~35–50 req/s at acceptable latency on a laptop
  core set). Needs horizontal scale-out of the API (several instances), which requires: sticky routing of a live stream
  to the instance that holds its in-memory segmenter, a shared rate-limit store (limits are in-process today), and a
  larger database (≈ 80 GB/year). The Postgres queue (~50k jobs/day ≈ 0.6/s) is fine.
- **1,000 businesses**: the in-process live-audio design should move to a dedicated audio-ingest tier (WebSocket or
  Sarvam streaming directly, sticky per stream) and the job queue to a separate worker fleet (`SUNDAY_WORKER_MODE=external`);
  sd.jobs needs pruning/partitioning; ~800 GB/year of rows needs retention and archival. Not built; documented.

## 4. Bottlenecks and what was done
| Bottleneck | Status |
|---|---|
| Connection pool queueing (single process) | Configurable (`DATABASE_POOL_SIZE`); scale with instances, keep within the Supabase pooler limit |
| In-memory live streams pin a stream to one process | Documented; per-business cap (`SUNDAY_LIVE_MAX_STREAMS_PER_BUSINESS`) prevents one shop starving others |
| CPU-heavy local Whisper | Not used in production (Sarvam is remote) |
| Silence billed by STT | Fixed: silent/empty audio is refused before any request |
| Unbounded statement analysis | Fixed earlier: 300 characters per statement, 200 statements per conversation |
| Rate limits per process | Documented; needs a shared store when scaling out |
| `sd.jobs` growth (done jobs kept) | Documented; ~0.7 KB/job; prune or partition before 100+ businesses |

## 5. Operating cost (estimated; verify current prices before deciding)
Prices change; the formulas matter more than the example numbers. Only Sarvam is unavoidable for multilingual speech.

| Item | Formula | 1 shop | 10 shops | 100 shops |
|---|---|---|---|---|
| Speech-to-text | audio hours/month × price per audio hour | ~19 h/month | ~190 h | ~1,900 h |
| LLM (optional; ~1.5k input + 200 output tokens per ask) | asks/month × price per ask | ~1,500 asks | ~15k | ~150k |
| Database | Supabase free (500 MB) → Pro | free (months) | Pro | Pro + compute add-on |
| API | Render free (demo) → small paid instance | free | 1 small paid | several instances |
| Web | Vercel Hobby (personal use) / Pro for commercial use | free | Pro | Pro |
| Scheduler | GitHub Actions (≈ 1,440 short runs/month) | free | free | free |

Example (assumption to verify): at an STT price of ₹30 per audio hour, one busy shop costs ≈ ₹570/month in speech,
10 shops ≈ ₹5,700, 100 shops ≈ ₹57,000. Read the actual rate from your Sarvam plan and replace it here; the hours are
what Sunday sends (VAD-gated speech only), which `GET /api/sunday/b/{biz}/live/usage` reports per business.
