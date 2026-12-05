# Datasets

Downloaded datasets live in `data/raw/<name>/` (git-ignored). Each owner appends a section: source, licence, size, checksum.

## UK-DALE (NILM, owner: nilm agent)

- **Dataset:** UK-DALE, Kelly & Knottenbelt, "The UK-DALE dataset, domestic appliance-level electricity demand and whole-house demand from five UK homes", Sci. Data 2:150007 (2015). Licence **CC BY 4.0**.
- **Official source (unreachable 2026-12-05):** UKERC EDC `data.ukedc.rl.ac.uk` / CEDA `dap.ceda.ac.uk` (HTTP 500 and empty listings, 3 attempts). REFIT (Strathclyde Pure portal, CC BY 4.0) was also unreachable: Cloudflare bot challenge on every file (3 attempts). See `docs/decisions/nilm.md`.
- **Mirror used:** Hugging Face `nz00shuuuu/uk-dale-haystack` (CC BY 4.0), `signals/h{1,2,5}/m{N}.npy` + `.t.npy`: float32 watts and int64 unix-ns timestamps, a 1:1 export of the official `ukdale.h5` (source sha256 `5cb9c07ec0da0ac4cc9e1a6ee6a7ba76561f4fe4367e6de78addaa2a63432092`, 6.33 GB, pinned in the mirror's `source_manifest.json`). URL: https://huggingface.co/datasets/nz00shuuuu/uk-dale-haystack
- **Second mirror (house 1 kettle only):** Hugging Face `SohamKarandikar-eaton/uk-dale-disaggregated-2017`, house 1 channel 10 (kettle) and channel 1, 2017-01-01 to 2017-04-26, 6 s. URL: https://huggingface.co/datasets/SohamKarandikar-eaton/uk-dale-disaggregated-2017
- **Local path:** `data/raw/ukdale/` (git-ignored). Downloaded size **1.51 GB** (1,507,092,339 bytes) in under 2 minutes. `ml/nilm/prepare.py` aligns every meter to the house mains (6 s) into `data/raw/ukdale/prepared/h{1,2,5}.npz` and writes `data/raw/ukdale/checksums.json`.
- **Content:** mains + kettle, fridge(-freezer), washing machine / washer-dryer, dishwasher, microwave. House 1: 2012-11-09 to 2017-04-26 (21.8 M samples; kettle only 2017-01 to 2017-04). House 2: 2013-02-17 to 2013-10-10 (2.78 M). House 5: 2014-06-29 to 2014-11-13 (1.76 M).
- **Use:** train houses 1 and 5, test house 2 (held out). The committed activation library and base-load days in `engine/artifacts/nilm/` come from house 2.

| file | bytes | sha256 |
| --- | ---: | --- |
| `hf_haystack/signals/h1/m1.npy` | 87,350,672 | `26203eb0ecedfbb8b6a17073fb2ed5bb2626433bf159f7edfcf9de7c51b39412` |
| `hf_haystack/signals/h1/m1.t.npy` | 174,701,216 | `a87c7921f21aecf230de8b48eebc63b01b97ed7f8f3dbfc33e1725b3a634aa98` |
| `hf_haystack/signals/h1/m12.npy` | 77,525,320 | `141cc0a873294b2bd9f23ae64190ee1fa732529b4b447c87ee72542dac403e91` |
| `hf_haystack/signals/h1/m12.t.npy` | 155,050,512 | `1014a403e90fc50789bd905592faa53688133d177711727765c0d8c134a74f09` |
| `hf_haystack/signals/h1/m13.npy` | 77,626,628 | `b61a1b2c01485bf9df489c476dc7be159782539e8ceb76ddbf61854b04105371` |
| `hf_haystack/signals/h1/m13.t.npy` | 155,253,128 | `1ffea527b8f47377c27aae89c5190cd5b04486225cb85768d6feaf01f24cf188` |
| `hf_haystack/signals/h1/m5.npy` | 78,223,868 | `56956d02404314e26a3f80255f0f5f8a202dd70dd8fbacb3d4d3732c76bb9126` |
| `hf_haystack/signals/h1/m5.t.npy` | 156,447,608 | `300e50846bb6f250c20aba1bf8999c67b7f9ac3c884bb0d7de58aae6c804d526` |
| `hf_haystack/signals/h1/m6.npy` | 79,277,696 | `527b000f7a6ede8de8bfcd1886ee291806cb08a9d826415bcfae6b2a550b708b` |
| `hf_haystack/signals/h1/m6.t.npy` | 158,555,264 | `74f94350ae6d94b1dc9d518ad0abde62a624edf388859d7baa7569c7dc0ecabb` |
| `hf_haystack/signals/h2/m1.npy` | 11,121,620 | `c54a9eec8e4828ff2ae90db0a871e00e6d1ca955fdba159a352971cd7e50015b` |
| `hf_haystack/signals/h2/m1.t.npy` | 22,243,112 | `4706f19e3fc1db4a9d8da824e96f94c71aff93e51f80995c5ab119ba9115d284` |
| `hf_haystack/signals/h2/m12.npy` | 6,745,008 | `2fe0bc31142051296bfc2277c98e60c143bf7c41face55cd134d735cddcce676` |
| `hf_haystack/signals/h2/m12.t.npy` | 13,489,888 | `3f91f382309affb4778d86e870c1d405ac20b03fbcaac204ca2e5df656b95378` |
| `hf_haystack/signals/h2/m13.npy` | 6,748,828 | `3e229b0f834b0772790274932716c11aa54c43c2aa0d0c5d6d2ff3eb08609fbe` |
| `hf_haystack/signals/h2/m13.t.npy` | 13,497,528 | `efb2967b09a5044778020c60bacbc6a9fa8fca18eca5676b391de3109c0dcd8c` |
| `hf_haystack/signals/h2/m14.npy` | 6,749,268 | `ed6055de9a82359d01c4bfc9c4311f9d1a09e96012d14bde5e9429ca3578ac21` |
| `hf_haystack/signals/h2/m14.t.npy` | 13,498,408 | `c2c8bb8e79b23ddedf901a46bb787d7b2ddefe54f3a638c1a76316af89a2ac4d` |
| `hf_haystack/signals/h2/m15.npy` | 6,742,204 | `ee50ccc710dbae7a8dc79b2bf12a70a32b90138624fe64851e8e149ac050703c` |
| `hf_haystack/signals/h2/m15.t.npy` | 13,484,280 | `0cf5341771d7bc869f4dd379d3abe96ac65da47fd3b7ed3975c5123a136d0ab7` |
| `hf_haystack/signals/h2/m8.npy` | 8,378,220 | `3ba55a0d01f305cc9152f320b5de94221cb3f4115567e03ff60b1057c3ea914a` |
| `hf_haystack/signals/h2/m8.t.npy` | 16,756,312 | `d23b729479c1923471e6f311afcbcda873df4f7aedd9852bf996c8c3e34a16c8` |
| `hf_haystack/signals/h5/m1.npy` | 7,052,532 | `2b3beb04a1f89d79cfe7b49c183e12f03b96f32d090c6384fbe9306335d416ba` |
| `hf_haystack/signals/h5/m1.t.npy` | 14,104,936 | `08aba844183c8ab01fdd8115bde5e2fce26fc93f081051a1968195d8fa8809aa` |
| `hf_haystack/signals/h5/m18.npy` | 3,943,548 | `26d7e12f68380a292343e2c05e0cb924ad34a67c2e70f11ef8e94f49c8ec0e0e` |
| `hf_haystack/signals/h5/m18.t.npy` | 7,886,968 | `560a73cf3faf7e250b1821f3b75ee9d4f93a7804f998e6a665ba1043fa46965c` |
| `hf_haystack/signals/h5/m19.npy` | 7,372,012 | `8119be256e097dfb66c759e8156f8717eb27e4df6207e7ac23eba930520395bf` |
| `hf_haystack/signals/h5/m19.t.npy` | 14,743,896 | `17b6ec16e8e99cb03fd8abf3156d3cfd43b89659e6a97b6d9c5a030314aa9948` |
| `hf_haystack/signals/h5/m22.npy` | 7,438,500 | `7c0c45fc6ff0cb5c6be99879243aa5d1987699ff4875980e565571ed864eb328` |
| `hf_haystack/signals/h5/m22.t.npy` | 14,876,872 | `a9c6b008b8a89cfeb9f0f3179b0973ae299170255b4c5ecd3005702febb98e76` |
| `hf_haystack/signals/h5/m23.npy` | 7,438,308 | `e4d60beb9624167593798fa02d4227a48b69ab880d01a4083588129bbede40e4` |
| `hf_haystack/signals/h5/m23.t.npy` | 14,876,488 | `917544cfd007e4686e4150ab3722e1afe985d454c8d26ca650f4eb07f039f7a5` |
| `hf_haystack/signals/h5/m24.npy` | 7,438,376 | `5aa81602414283f2185d31be73aae19b75ac64707eb373d0327ebcd9d3d37045` |
| `hf_haystack/signals/h5/m24.t.npy` | 14,876,624 | `6d31d1ce99d1660ad9506f4404a5c62f4bf0a13fccbb6b6e383080b9d6b2f09e` |
| `hf_soham_h1_2017/data/channel_1-00000-of-00001.parquet` | 21,544,004 | `d7b4d1e2fd9778339f63f913913b223f99665b97026d3a67134d96199d598bfb` |
| `hf_soham_h1_2017/data/channel_10-00000-of-00001.parquet` | 17,283,131 | `47f0b8f56e128fc90e18bd5a1ec2635f0a4c9aeeecca481be5016785221445f5` |

## ASHRAE Global Thermal Comfort Database II (comfort, owner: comfort agent)

- Source: CBE, UC Berkeley, GitHub distribution https://github.com/CenterForTheBuiltEnvironment/ashrae-db-II
  (`v2.1.0/db_measurements_v2.1.0.csv.gz`, `v2.1.0/db_metadata.csv`), downloaded 2026-12-05 with curl, first attempt.
  The same database is published on Dryad, doi:10.6078/D1F671.
- Citation: Földváry Ličina V. et al. (2018), "Development of the ASHRAE Global Thermal Comfort Database II",
  Building and Environment 142.
- Licence: the GitHub repository has no licence file; the Dryad release of the database is CC0 1.0 (Dryad's
  default for all datasets).
- Size: 109,033 rows x 53 columns; 89,696 rows have air temperature, clo, met, RH and thermal sensation (used for
  training), 750 buildings, 38,172 rows with a subject id.
- Location: `data/raw/ashrae/` (git-ignored). Training: `ml/comfort/train.py`.

| file | bytes | sha256 |
| --- | ---: | --- |
| `db_measurements_v2.1.0.csv.gz` | 3,033,632 | `9722be588ec3e779de21679513711e2d980138359a1b44bb9775e9499bc68380` |
| `db_metadata.csv` | 226,093 | `af6770a2b469f079cd172bd6632d1ae726a3a663515126816ff6d2d8f51bfc10` |

## ESC-50 (audio, owner: audio agent)

- Source: https://github.com/karoldvl/ESC-50/archive/master.zip (official GitHub repo, K. J. Piczak 2015), downloaded 2026-12-05.
- Licence: dataset as a whole CC BY-NC 3.0 (ESC-10 subset CC BY 3.0); per-clip Freesound licences (CC0 / CC BY / CC BY-NC) listed in `ESC-50-master/LICENSE`.
- Size: 645,695,005 bytes zip, 2000 clips x 5 s, 44.1 kHz. SHA-256 `805afc618aff80eff0641d51311647871fead5807da68bb18e43a27db47a79ce`.
- Path: `data/raw/esc50/ESC-50-master/`. Used for: home-event head training (folds 1-3 train, 4 val, 5 test), background mixing for augmentation (train folds only), 5-shot evaluation (fold 5).

## FSD50K subset (audio, owner: audio agent)

- Source: Zenodo record 4060432 (https://zenodo.org/records/4060432), Fonseca et al., FSD50K, IEEE/ACM TASLP 2022. Metadata (`FSD50K.ground_truth.zip`, `FSD50K.metadata.zip`, `FSD50K.doc.zip`) downloaded in full; audio members pulled individually from the split zip (`FSD50K.dev_audio.z01-.zip`, `FSD50K.eval_audio.z01-.zip`) with HTTP range requests by `ml/audio/fetch_fsd50k_subset.py`.
- Licence: dataset CC BY 4.0; each clip keeps its Freesound licence (CC0, CC BY 3.0, CC BY-NC 3.0, Sampling+), recorded per clip in `data/raw/fsd50k/subset.csv` (`license`, `uploader`, `title`).
- Size: 2582 clips (879 eval, 1703 dev), 1.97 GB, 21 minutes of downloading. SHA-256 of `subset.csv` (clip list) `129c43b00faca1e603ad512bf77676a58e15a623e68d9a6cdc729cece282f54a`; ground truth zip `db2396260a7b1fb06feb6ccac71685794fc89917d71c3a8d64a1de85c2cc0ebf`; metadata zip `9a738e032546f9a2c6e3d04566928d04a65fb79b422cc9d78bb781723537bd19`.
- Selection: clips whose ground-truth labels map to the home-event classes (Water_tap_and_faucet, Sink, Bathtub, Fill, Pour, Drip, Boiling, Slam, Door, Thump_and_thud, Shatter, Alarm, Speech, household "other" labels) plus Freesound-tag matches for fridge, washing machine, kettle, smoke alarm and beep; capped per class, clips <= 2.6 MB.
- Path: `data/raw/fsd50k/clips/{dev,eval}/<fname>.wav`. Demo clips derived from CC0 / CC BY eval clips are in `frontend/public/audio-samples/` with attribution in `LICENSES.md` there.

## FSD50K second pull (audio, owner: audio agent)

- Source and licence: as above (Zenodo record 4060432, per-clip Freesound licences: 403 CC0, 323 CC BY 3.0, 65 CC BY-NC 3.0, 18 Sampling+), pulled by `ml/audio/fetch_fsd50k_extra.py` with the same range-request reader.
- Size: 809 clips, 0.51 GB, 7 minutes of downloading. List with role, labels, licence, uploader and byte size in `data/raw/fsd50k/extra.csv`, SHA-256 `02cdf45caac7780bcefc3bc32f452ccbdc011170acd52168da63687bcf6778d0`.
- Content: weak classes for training (dev: 160 door slam, 149 thump/impact, 100 appliance beep, 81 drip), the same classes added to the held-out set (eval: 50 door, 60 impact, 15 drip, 4 beep), and 190 non-target eval clips (60 music, 50 speech, 35 applause, 35 crowd, 10 cheering, none carrying a target label) used only to count false alarms per hour. No further fridge clips exist in FSD50K under the fridge/refrigerator/freezer tags (all were already in the first pull).

## DESED, SINS (audio)

- Not downloaded. DESED's real recordings are distributed as YouTube IDs and its synthetic soundbank is largely FSD50K/Freesound material we already pull directly; SINS (DCASE 2018 task 5) is a 4-channel activity corpus whose zips are several GB each and labels activities, not events. Both would share Zenodo's per-IP rate limit with the FSD50K pull inside a 15-minute window. Domestic background for room simulation comes from ESC-50 background categories and FSD50K household "other" clips instead (split-disjoint pools, see `ml/audio/embed_room.py`).

## YAMNet weights (audio)

- `https://storage.googleapis.com/audioset/yamnet.h5` and `yamnet_class_map.csv` from tensorflow/models (Apache 2.0), cached in `ml/audio/.cache/` (ignored); converted to `frontend/public/models/audio/yamnet.onnx`.

## CLIP ONNX weights (fridge, owner: hardware agent)

- **Model:** OpenAI CLIP ViT-B/32 (deployed), ViT-B/16 and ViT-L/14 (compared), ONNX exports by Xenova on Hugging Face
  (`Xenova/clip-vit-base-patch32`, `-patch16`, `clip-vit-large-patch14`). Licence **MIT** (OpenAI CLIP).
- **Fetch:** `uv run --project engine python -m homeostat.fridge.fetch_model --model clip-b32` (vision tower only, enough
  for the engine; add `--text` to rebuild `engine/artifacts/fridge/text_*.npz` with `homeostat.fridge.build_vocab`).
- **Local path:** `data/models/clip/<model>/` (git-ignored).

| file | bytes | sha256 |
| --- | ---: | --- |
| `clip-b32/vision_model_quantized.onnx` | 89,117,001 | `583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299` |
| `clip-b32/text_model.onnx` | 254,058,553 | `3f6571f5bad13a97c469c1622e1cfc4d9aef78b79fdbfcff804ca357bfada8cc` |

## Fridge recipes and photos (owner: hardware agent)

- **Recipes:** Public Domain Recipes, https://github.com/ronaldl29/public-domain-recipes at commit
  `6641f0cb2802e0bd413b4009d7b7e1e668aa7e83`, licence **Unlicense** (public domain). 447 Markdown files parsed by
  `homeostat.fridge.recipes` into `engine/artifacts/fridge/recipes.json` (425 recipes with ingredients and steps,
  committed, 0.6 MB). The clone itself is not kept.
- **Photos:** 10 CC BY / BY-SA / CC0 fridge-interior photos from Flickr found through the Openverse API, committed in
  `tools/sim-devices/assets/fridge/` (1.8 MB) with credits in `tools/sim-devices/assets/LICENSES.md`. Wikimedia Commons
  was the first choice but its API answered 403 (robot policy) to this client.

## Wi-Fi CSI (owner: csi agent)

| Dataset | Source | Licence | Size | Checksum | Local path |
| --- | --- | --- | --- | --- | --- |
| NTU-Fi HAR | SenseFi benchmark Google Drive folder `1R0R8SlVbLI1iUFQCzh_mH90H_4CW2iwt` (github.com/xyanchen/WiFi-CSI-Sensing-Benchmark), file `NTU-Fi_HAR.zip` | research use (SenseFi distribution) | 4,740,430,217 B | sha256 44d86a415054f746b490d8673c3b4eddd284e409d8cfbb18c388fb906fac45d2 | `data/raw/ntu-fi/` |
| UT-HAR | same folder, `UT_HAR.zip` (npy arrays named .csv, loaded with `allow_pickle=False`) | research use (SenseFi distribution of Yousefi et al. 2017) | 383,128,602 B | sha256 5a0adaf244f5fa656e32250c5ac8fd53a4d1fdae8005739b4bbd336dcf1aae94 | `data/raw/ut-har/` |
| Wallhack1.8k | Zenodo 13950918, `wallhack1.8k.zip` | CC BY 4.0 | 135,133,863 B | md5 57a0b9baa3532e1172b25d756536071a | `data/raw/wallhack1.8k/` |
| Intel Wi-Fi CSI Respiratory Sensing Dataset | Zenodo 20122379, the seven `CSI_complex1_aligned_fixedPiOffset_20MHz_*.csv` files | CC BY 4.0 | 49.1 MB total | md5 per file in the Zenodo record | `data/raw/intel-resp/` |
| ESP32 through-wall presence (DP_LOS, DP_NLOS) | Zenodo 8021099 | CC BY 4.0 | 7.4 MB | md5 1dc93fae1800f93598eab74a4ebdd39e, f9b318d0e9b1531caf6938cffe961293 | `data/raw/esp32-dp/` (downloaded, not used) |
| MM-Fi | Google Drive `1zDbhfH3BV-xCZVUHmK65EgVV1HMDEYcz` (E01-E04 zips, 19-22 GB each) | CC BY-NC 4.0 | not obtained (Drive quota exceeded, see docs/blockers/csi.md) | | `data/raw/mm-fi/` (index attempts only) |

NTU-Fi Human-ID (2.8 GB) was skipped. Total CSI download about 5.3 GB in about 5 minutes of transfer, plus about
20 minutes of failed MM-Fi range requests. `.mat` files are read with `scipy.io.loadmat` (v5 only, object arrays
dropped); no pickle is loaded anywhere. Prepared arrays: `data/raw/_csi_work/` (`ml/csi/prep_*.py`).

## LoadProfileGenerator example results (twin, owner: foundation agent; not used)

Downloaded 2026-12-05 while looking for a published LPG day; none of it drives the twin (see `docs/blockers/foundation.md`). Local path `data/raw/lpg/` (git-ignored), 18 MB.

- `chr14/Results_CHH_13.zip`: https://www.loadprofilegenerator.de/results2/Results_CHH_13.zip, LPG 5.8.0 example result of CHR14 "3+ adults: couple both at work + senior at home", 2016, 1-minute household sum profiles (electricity, cold water, warm water). Licence: none stated for result files (the site's licence page covers the program: free use, link back to loadprofilegenerator.de). 9,077,124 bytes, sha256 `5f319009dcd4841f44ac911c9f0634834f45a177f3e8e0fcbb17ec591a09ed30`.
- `chr14/CHR14_overview.pdf`: https://www.loadprofilegenerator.de/results2/Overview.CHR143adultsCouple.30-64years.bothatworkSeniorathome.pdf, report of the same run. 8,625,145 bytes, sha256 `e922c632495b56e39fee644747be07b457890ee06f2b6e598eddf904c5746891`.
- `maintal/`: Zenodo 10513886 (CC BY 4.0), `example_output_data.zip` (HiSIM output for CHR01) 1,002,603 bytes, sha256 `593de5d50aac57534a700c904762a35192d1dcf76e05f456aab5f84b1af6de45`; `data_description.csv` sha256 `1053d1ccfb0f86b36d0db2ed4c3d9e660ec2ecf9f6aa7f85382945a5b424008b`; `HaushalteTemplates.csv` sha256 `0330a9201bc5661edaac72e2a429e3b19e5afeddff52284ae3ab6f97a6a647b1`.

## MM-Fi subset (CSI pose, owner: csi agent)

- Source: MM-Fi (Yang et al., NeurIPS 2023 Datasets and Benchmarks), official Google Drive part `MMFi_Dataset_E04.zip` (id 1-XTwxO0ymJ1AtI5HsOOjD-XTrIHKPaA1, 20,953,639,005 bytes). Licence CC BY-NC 4.0 (research, non-commercial).
- Fetched 2026-12-05 07:18-07:28 with `uv run --project ml/csi python ml/csi/mmfi_fetch.py --subjects 4 --minutes 17`: HTTP range requests read only the zip central directory, the `wifi-csi/frame*.mat` members and `ground_truth.npy` (about 1.5 GB transferred); no other modality, nothing executed.
- Stored: `data/raw/mm-fi/E04/S31..S34/A01..A27/wifi.npz` (108 files, 659,130,643 bytes; amp/phase [297, 3, 114, 10] + 3D keypoints [297, 17, 3]). sha256 of the sorted `sha256sum` listing of the 108 files: `24e35ed4253579b7af2c76cc6c1445b23920788b5e9d1c4f3ceb56c959d4c0bf`. Zip index: `data/raw/mm-fi/E04_index.json`.

## NIST BreatheSmart v2 (CSI breathing reference, owner: csi agent)

- Source: data.nist.gov mds2-2963 (DOI 10.1109/ACCESS.2022.3230003), NIST open licence (https://www.nist.gov/open/license). Real 802.11n 3x3 CSI of an anatomically correct breathing manikin with programmed rate (3-30 bpm), 60 s per recording at 10 frames/s.
- `data/raw/nist-breathesmart/BreatheSmartv2.zip`: 212,364,941 bytes, sha256 `512eca8a0c5994b0e95bbebffb2ad3cebcf963fc56ebc785533a10f73e35798f` (matches the NIST record).
- `data/raw/nist-breathesmart/ReadMe_v2.docx`: 148,376 bytes, sha256 `8339752fc73850c433494223f90dc9b72e5b7f152ba57028c7e8dc30c901d25d`.
