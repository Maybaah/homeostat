# NILM blockers and skipped items

- UK-DALE official (UKERC EDC / CEDA) and REFIT official (Strathclyde, Cloudflare bot challenge) unreachable after 3 attempts each; Hugging Face mirrors of UK-DALE used instead (see decisions).
- Cross-house generalisation is weak for washing machine (house 2 F1 0.16 at 20 W, SAE 1.40; training houses only have washer-dryers), dishwasher (F1 0.23 at 10 W) and microwave (F1 0.22). Kettle (0.95) and fridge (0.88) are solid. Not fixed: no time for more training data (houses 3/4 not in the mirror) or architecture search.
- Skipped: settled (30 min delayed, full-context) estimates are computed by StreamingDisaggregator.settled() but not published; no per-frame `lagS` field in PowerFrame (lag is in the model name, card and DataSource note).
- The detector resets its buffer when the twin clock jumps (seek, day wrap); the first 30 s after a jump use a warm-up of synthesized base load.
