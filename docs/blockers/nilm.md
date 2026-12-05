# NILM blockers and skipped items

- UK-DALE official (UKERC EDC / CEDA) and REFIT official (Strathclyde, Cloudflare bot challenge) unreachable after 3 attempts each; Hugging Face mirrors of UK-DALE used instead (see decisions).
- Cross-house generalisation on house 2: washing machine fixed in the second pass (F1 0.74 offline, 0.60 live; was 0.16). Dishwasher (F1 0.23 offline, 0.28 live) and microwave (0.22, 0.18) are still weak and shown as `degraded`: their retrains stalled on the shared GPU and were stopped. The kettle candidate with the on/off head (live F1 0.89 vs 0.83) was not promoted because its offline F1 fell 0.022 (rule: at most 0.02). Kettle (0.95) and fridge (0.88) are solid.
- Washer/dishwasher/microwave cannot switch on during a boil or for 60 s after it (rule, not learnt): a real washer start within that minute is reported up to 60 s late.
- Skipped: settled (30 min delayed, full-context) estimates are computed by StreamingDisaggregator.settled() but not published; no per-frame `lagS` field in PowerFrame (lag is in the model name, card and DataSource note).
- The detector resets its buffer when the twin clock jumps (seek, day wrap); the first 30 s after a jump use a warm-up of synthesized base load.
