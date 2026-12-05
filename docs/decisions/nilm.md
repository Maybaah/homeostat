# NILM decisions

- UK-DALE official (UKERC EDC) unreachable, 3 attempts on 2026-12-05 01:30: data.ukedc.rl.ac.uk returns its generic HTML page for every file path; dap.ceda.ac.uk returns HTTP 500 for every path (also unrelated /badc/); data.ceda.ac.uk lists 0 files under UK-DALE-2015 and UK-DALE-2017.
- REFIT official (Strathclyde Pure portal, CC BY 4.0, 489 MB 7z) unreachable, 3 attempts: every file URL answers 403 with a Cloudflare bot challenge (plain curl, browser UA + referer, other file). Bot checks are not bypassed.
- Fallback data: Hugging Face mirror `nz00shuuuu/uk-dale-haystack` (CC BY 4.0), whose `signals/h{1,2,5}/m{N}.npy` are float32 watts converted 1:1 from the official `ukdale.h5` (source sha256 pinned in its source_manifest.json), plus `SohamKarandikar-eaton/uk-dale-disaggregated-2017` for house 1 kettle (channel 10), which the haystack mirror drops. Real UK-DALE readings, not synthetic.
