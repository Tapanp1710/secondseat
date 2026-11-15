# Sunday speaker verification: method and synthetic evaluation

Everything on this page was measured on SYNTHETIC speech: two Windows SAPI text-to-speech voices ("Microsoft David Desktop",
"Microsoft Zira Desktop") plus numpy degradations. Two TTS voices are not people. These numbers are a regression and
calibration harness, NOT a real-world accuracy claim, and the verifier is NOT authentication.

Reproduce: `.venv/Scripts/python.exe scripts/eval_speaker.py` (Windows only; audio is generated into a temp dir at run time,
nothing is stored in the repo; `--module path/to/old_speaker.py` evaluates an older version, `--customer-max` changes the
bridge cut-off, `--cache DIR` reuses rendered audio outside the repo). Roughly 10 s of compute plus about 15 s of speech synthesis.

## Method

### v1 "mfcc-stats-v1" (before)
Per utterance: MFCC mean + std + delta-std over voiced frames and a median log-F0, one distance to a centroid, `score = exp(-d/5)`.
Needs 1.0 s of voiced audio.

### v2 "mfcc-vq-v2" (now)
* MFCC c2..c19 (level and tilt dropped). Voiced frames = energy above peak-25 dB and 8 dB above the clip's own noise floor.
* Enrolment stores a codebook of up to 32 mel-domain codewords (with counts), a median log-F0, one small embedding per sample and a
  held-out spread (a codebook trained on 3/4 of the enrolment frames scoring the other 1/4). Features only, no audio; a profile is about 12 KB of JSON.
* Verification is frame-level vector quantisation: mean distance of each test frame to its nearest codeword, divided by the profile's own
  held-out spread (ratio r: about 1.0 for the same voice, 1.4 to 1.7 for the other TTS voice).
* Penalties that can only lower the score: short audio (up to +0.24 in r at 0 s, fading to 0 at 1.5 s of voiced audio) and a median pitch more
  than 0.30 log-units away (when both are known). `score = exp(-max(r-1,0)/0.30)`.
* Additive-noise compensation (the clip's estimated noise floor is added to the codewords before comparing) and an SNR estimate from the
  quietest 20 % of frames: SNR < 10 dB gives `insufficient_audio` (reason `too_noisy`); SNR < 20 dB can reach `uncertain` at best (reason
  `noisy_audio`), never `match`.
* Less than 0.35 s of voiced audio gives `insufficient_audio` (reason `too_short`); enrolment needs 3.0 s voiced in total.
* Thresholds keep their values (`match` 0.60, `uncertain` 0.42) but the score scale is new. They were checked so that customer-to-shopkeeper is 0 on both
  the main set and the near-voice stress set; match at r about 1.15 is where that stops being true with the short-audio penalty in place
  (with the penalty at half strength the stress set had 9 false identifications; with a looser match at r 1.20, 17).
* v1 profiles in the database still verify with the original v1 scorer (reported with `method: "mfcc-stats-v1"`). They cannot be extended with
  `add_sample` / `merge`; re-enrol them.

### Why v1 failed on short phrases (measured on the clean SAPI set)
* Voiced content is tiny: a 1.3 to 2.5 s phrase has only 0.4 to 1.3 s of voiced frames; "55." is about 0.4 to 0.6 s.
* The utterance MEAN of MFCCs depends on which phonemes were said, not only on who said them. For Zira's short phrases against her own long-sentence
  enrolment, the mean-feature squared distance was 9 to 96, while David's phrases gave 26 to 126: the two overlapped.
* STD features were duration-dependent: 1.5 to 23 (squared distance) for same-voice phrases and up to 38 for other-voice phrases.
* The pitch estimate was unstable on short clips (Zira phrases came out at 151 to 235 Hz against a 182 Hz long-sentence median), and David's phrases often
  had no pitch estimate at all (fewer than 10 periodic frames), so the strongest cue silently vanished.
* One long sentence builds a centroid of that sentence's phoneme mix; a short phrase has a different mix.

Frame-level quantisation removes the phoneme-mix dependence; duration enters only through a small, explicit penalty.

## Dataset (synthetic)
* Voices: Zira and David, 16 kHz mono 16-bit. Each voice is evaluated as the shopkeeper (the other is the customer), both ways round.
* Enrolment conditions: `long` = one 9 s sentence; `short5` = five short phrases (1.5 to 2.5 s each).
* Test utterances: 11 short (0.4 to 1.3 s voiced, e.g. "55.", "Okay.", "It is sixty.") and 5 medium (2 to 4 s) phrases, none used for enrolment.
  Note: SAPI reads "55." and "Fifty five." identically, so the two short items are the same audio.
* Conditions: `clean`; SAPI rate -2 and +2; `quiet` (SAPI volume 35); additive pink noise at 20, 10 and 5 dB SNR; babble-like noise (pink noise with speech-like
  slow envelopes) at 10 dB; `distance` (about 18 dB attenuation, 2.8 kHz low-pass, 0.35 s synthetic reverb, fixed noise floor); `clipped`.
* Near-voice stress customers: the SHOPKEEPER's own voice resampled by x0.80, x0.90, x1.10 and x1.25 (pitch and formants scale together). They are
  extra customers that sound similar to the shopkeeper; reported separately; 768 trials per method.
* Role mapping is the live bridge's `role_for`, reimplemented in the script: `match` is shopkeeper; `no_match` with score below the customer cut-off
  (0.30) is customer; everything else (`uncertain`, `insufficient_audio`, `no_match` at or above the cut-off) is unknown.
* Column key: `S>S` correct shopkeeper, `S>unk` shopkeeper called unknown, `S>C` shopkeeper called customer, `C>S(FALSE ID)` customer called shopkeeper
  (the critical error), `C>unk`, `C>C` correct customer. 1280 main-set trials per method (640 shopkeeper, 640 customer).

## Results (customer cut-off 0.30, as in the bridge today)

### Totals by enrolment and utterance length
Before (v1):

#### Totals by enrolment x length

| condition | S>S | S>unk | S>C | C>S(FALSE ID) | C>unk | C>C |
|---|---:|---:|---:|---:|---:|---:|
| long / short | 4 | 127 | 89 | 0 | 96 | 124 |
| long / medium | 32 | 36 | 32 | 0 | 9 | 91 |
| short5 / short | 8 | 138 | 74 | 0 | 96 | 124 |
| short5 / medium | 49 | 30 | 21 | 0 | 30 | 70 |
| ALL | 93 | 331 | 216 | 0 | 231 | 409 |

After (v2):

#### Totals by enrolment x length

| condition | S>S | S>unk | S>C | C>S(FALSE ID) | C>unk | C>C |
|---|---:|---:|---:|---:|---:|---:|
| long / short | 93 | 124 | 3 | 0 | 73 | 147 |
| long / medium | 57 | 43 | 0 | 0 | 23 | 77 |
| short5 / short | 114 | 106 | 0 | 0 | 74 | 146 |
| short5 / medium | 59 | 41 | 0 | 0 | 23 | 77 |
| ALL | 323 | 314 | 3 | 0 | 193 | 447 |

Near-voice stress customers called shopkeeper: v1 57 of 768; v2 0 of 768.

### Short utterances, per condition
Before (v1), enrolment on one long sentence:

#### Enrolment: long / test utterances: short

| condition | S>S | S>unk | S>C | C>S(FALSE ID) | C>unk | C>C |
|---|---:|---:|---:|---:|---:|---:|
| clean | 2 | 20 | 0 | 0 | 15 | 7 |
| rate-2 | 2 | 20 | 0 | 0 | 14 | 8 |
| rate+2 | 0 | 22 | 0 | 0 | 22 | 0 |
| quiet | 0 | 22 | 0 | 0 | 18 | 4 |
| pink20dB | 0 | 0 | 22 | 0 | 0 | 22 |
| pink10dB | 0 | 0 | 22 | 0 | 0 | 22 |
| pink5dB | 0 | 0 | 22 | 0 | 0 | 22 |
| babble10dB | 0 | 0 | 22 | 0 | 0 | 22 |
| distance | 0 | 22 | 0 | 0 | 13 | 9 |
| clipped | 0 | 21 | 1 | 0 | 14 | 8 |
| ALL | 4 | 127 | 89 | 0 | 96 | 124 |

After (v2), enrolment on one long sentence:

#### Enrolment: long / test utterances: short

| condition | S>S | S>unk | S>C | C>S(FALSE ID) | C>unk | C>C |
|---|---:|---:|---:|---:|---:|---:|
| clean | 19 | 3 | 0 | 0 | 0 | 22 |
| rate-2 | 19 | 3 | 0 | 0 | 0 | 22 |
| rate+2 | 17 | 5 | 0 | 0 | 3 | 19 |
| quiet | 20 | 2 | 0 | 0 | 0 | 22 |
| pink20dB | 5 | 17 | 0 | 0 | 8 | 14 |
| pink10dB | 0 | 22 | 0 | 0 | 22 | 0 |
| pink5dB | 0 | 22 | 0 | 0 | 22 | 0 |
| babble10dB | 0 | 22 | 0 | 0 | 18 | 4 |
| distance | 5 | 15 | 2 | 0 | 0 | 22 |
| clipped | 8 | 13 | 1 | 0 | 0 | 22 |
| ALL | 93 | 124 | 3 | 0 | 73 | 147 |

Before (v1), enrolment on five short phrases:

#### Enrolment: short5 / test utterances: short

| condition | S>S | S>unk | S>C | C>S(FALSE ID) | C>unk | C>C |
|---|---:|---:|---:|---:|---:|---:|
| clean | 3 | 19 | 0 | 0 | 15 | 7 |
| rate-2 | 4 | 18 | 0 | 0 | 14 | 8 |
| rate+2 | 0 | 22 | 0 | 0 | 22 | 0 |
| quiet | 0 | 22 | 0 | 0 | 18 | 4 |
| pink20dB | 0 | 14 | 8 | 0 | 0 | 22 |
| pink10dB | 0 | 0 | 22 | 0 | 0 | 22 |
| pink5dB | 0 | 0 | 22 | 0 | 0 | 22 |
| babble10dB | 0 | 0 | 22 | 0 | 0 | 22 |
| distance | 0 | 22 | 0 | 0 | 13 | 9 |
| clipped | 1 | 21 | 0 | 0 | 14 | 8 |
| ALL | 8 | 138 | 74 | 0 | 96 | 124 |

After (v2), enrolment on five short phrases:

#### Enrolment: short5 / test utterances: short

| condition | S>S | S>unk | S>C | C>S(FALSE ID) | C>unk | C>C |
|---|---:|---:|---:|---:|---:|---:|
| clean | 22 | 0 | 0 | 0 | 0 | 22 |
| rate-2 | 22 | 0 | 0 | 0 | 0 | 22 |
| rate+2 | 19 | 3 | 0 | 0 | 3 | 19 |
| quiet | 22 | 0 | 0 | 0 | 0 | 22 |
| pink20dB | 5 | 17 | 0 | 0 | 9 | 13 |
| pink10dB | 0 | 22 | 0 | 0 | 22 | 0 |
| pink5dB | 0 | 22 | 0 | 0 | 22 | 0 |
| babble10dB | 0 | 22 | 0 | 0 | 18 | 4 |
| distance | 12 | 10 | 0 | 0 | 0 | 22 |
| clipped | 12 | 10 | 0 | 0 | 0 | 22 |
| ALL | 114 | 106 | 0 | 0 | 74 | 146 |

### Medium utterances, five-short-phrase enrolment
Before (v1):

#### Enrolment: short5 / test utterances: medium

| condition | S>S | S>unk | S>C | C>S(FALSE ID) | C>unk | C>C |
|---|---:|---:|---:|---:|---:|---:|
| clean | 10 | 0 | 0 | 0 | 6 | 4 |
| rate-2 | 10 | 0 | 0 | 0 | 5 | 5 |
| rate+2 | 10 | 0 | 0 | 0 | 7 | 3 |
| quiet | 10 | 0 | 0 | 0 | 6 | 4 |
| pink20dB | 0 | 10 | 0 | 0 | 0 | 10 |
| pink10dB | 0 | 3 | 7 | 0 | 0 | 10 |
| pink5dB | 0 | 0 | 10 | 0 | 0 | 10 |
| babble10dB | 0 | 6 | 4 | 0 | 0 | 10 |
| distance | 0 | 10 | 0 | 0 | 0 | 10 |
| clipped | 9 | 1 | 0 | 0 | 6 | 4 |
| ALL | 49 | 30 | 21 | 0 | 30 | 70 |

After (v2):

#### Enrolment: short5 / test utterances: medium

| condition | S>S | S>unk | S>C | C>S(FALSE ID) | C>unk | C>C |
|---|---:|---:|---:|---:|---:|---:|
| clean | 10 | 0 | 0 | 0 | 0 | 10 |
| rate-2 | 10 | 0 | 0 | 0 | 0 | 10 |
| rate+2 | 10 | 0 | 0 | 0 | 0 | 10 |
| quiet | 10 | 0 | 0 | 0 | 0 | 10 |
| pink20dB | 1 | 9 | 0 | 0 | 0 | 10 |
| pink10dB | 0 | 10 | 0 | 0 | 9 | 1 |
| pink5dB | 0 | 10 | 0 | 0 | 10 | 0 |
| babble10dB | 0 | 10 | 0 | 0 | 4 | 6 |
| distance | 8 | 2 | 0 | 0 | 0 | 10 |
| clipped | 10 | 0 | 0 | 0 | 0 | 10 |
| ALL | 59 | 41 | 0 | 0 | 23 | 77 |

### Near-voice stress set, v2

#### Near-voice customers (shopkeeper's own TTS voice resampled; pitch and formants scale together)

| enrol | shift | length | n | customer->shopkeeper | customer->unknown | customer->customer |
|---|---|---|---:|---:|---:|---:|
| long | x0.80 | short | 66 | 0 | 1 | 65 |
| long | x0.80 | medium | 30 | 0 | 0 | 30 |
| long | x0.90 | short | 66 | 0 | 27 | 39 |
| long | x0.90 | medium | 30 | 0 | 27 | 3 |
| long | x1.10 | short | 66 | 0 | 25 | 41 |
| long | x1.10 | medium | 30 | 0 | 26 | 4 |
| long | x1.25 | short | 66 | 0 | 7 | 59 |
| long | x1.25 | medium | 30 | 0 | 0 | 30 |
| short5 | x0.80 | short | 66 | 0 | 1 | 65 |
| short5 | x0.80 | medium | 30 | 0 | 0 | 30 |
| short5 | x0.90 | short | 66 | 0 | 28 | 38 |
| short5 | x0.90 | medium | 30 | 0 | 30 | 0 |
| short5 | x1.10 | short | 66 | 0 | 30 | 36 |
| short5 | x1.10 | medium | 30 | 0 | 30 | 0 |
| short5 | x1.25 | short | 66 | 0 | 7 | 59 |
| short5 | x1.25 | medium | 30 | 0 | 0 | 30 |

FALSE shopkeeper identifications on near-voice stress set: 0 of 768

### Customer cut-off sweep (v2, all 1280 main-set trials)
| customer cut-off | S>S | S>unk | S>C | C>S | C>unk | C>C |
|---|---:|---:|---:|---:|---:|---:|
| 0.20 | 323 | 317 | 0 | 0 | 204 | 436 |
| 0.25 | 323 | 317 | 0 | 0 | 195 | 445 |
| 0.30 | 323 | 314 | 3 | 0 | 193 | 447 |
| 0.40 | 323 | 302 | 15 | 0 | 192 | 448 |

Recommendation: set `CUSTOMER_MAX_SCORE` to 0.25 in `live.py` (no shopkeeper called customer on this set, at the cost of 2 correct customer calls versus 0.30);
0.40 would mislabel 15 shopkeepers. Role mapping is otherwise unchanged.

## Reading the numbers honestly
* In clean, rate-changed and quiet conditions v2 identifies the shopkeeper in nearly all phrases and calls the other voice a customer every time.
  Most remaining `S>unk` are in noise, reverb and clipping, where the module declines to match (noise gating, `uncertain` cap) instead of guessing.
* Noise robustness is limited: at 10 and 5 dB SNR the answer is `insufficient_audio` (unknown). At 20 dB most phrases are capped at `uncertain`.
* The SNR gate uses the quietest 20 % of frames of each clip, so gapless audio is judged noisier than it is. How real voice-activity-detector segments
  behave is untested.
* The two voices differ strongly (male and female). A customer within roughly 10 % of the shopkeeper's pitch and vocal tract is only handled by the conservative
  `uncertain` band; real similar-sounding family members should be expected to land in `uncertain` or, worse, `match`. The short-audio penalty and the 0.60
  match threshold were chosen while looking at this same stress set, so its 0 false identifications is a tuned result, not an independent test.
* Real microphones, rooms, accents, colds and mood are not covered. "uncertain" must lead to human confirmation and "match" must never unlock anything sensitive.

## Interface (for the coordinator)
`METHOD`, `THRESHOLDS`, `embed`, `enrol(samples)`, `verify(profile, pcm)` are unchanged in shape. New: `add_sample(profile, pcm)` (returns a new profile and rejects a
sample that does not sound like the profile), `merge(profile_a, profile_b)`, `MIN_VOICED_SECONDS`, `SNR_MIN_DB`, `SNR_MATCH_DB`. `verify` may add a `reason` key
(`too_short`, `too_noisy`, `noisy_audio`). Profiles gain keys (`codebook`, `counts`, `f0`, `f0_samples`, `sample_embeddings`, `sample_rate`); the old keys remain.
