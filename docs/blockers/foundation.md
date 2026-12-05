# Foundation blockers

## LPG day: no published LoadProfileGenerator day usable for the twin (2026-12-05)

Goal: ground the twin day in published LoadProfileGenerator (LPG) output (per-person actions and/or per-device profiles, 3+ adults/teens, 1-minute, one weekday) without running LPG. Outcome: **nothing usable**, no code changed; the twin day stays the seeded activity-chain simulator labelled `synthetic`. Search took about 12 minutes and 18 MB of downloads (kept in `data/raw/lpg/`, git-ignored, checksums in `data/README.md`).

What was searched:

| source | what it offers | why not usable |
| --- | --- | --- |
| loadprofilegenerator.de/results2/ (`Results_CHH_0..61.zip`, one per predefined household, LPG 5.8.0, 2016) | `Results_CHH_13.zip` = CHR14 "3+ adults: couple both at work + senior at home": `SumProfiles.{Electricity,Cold Water,Warm Water}.csv`, 1-minute, full year 2016 | household totals only: no persons, no actions, no per-device profiles. The site's licence page covers the program, not the result files. |
| loadprofilegenerator.de/results2/Overview.CHR14...pdf (68 pages) | report of the same run: persons (Hanna 45, Michael 46, Wilma 80), activity frequency, time use per affordance, location distribution | every per-person statistic is a raster chart (no numbers to parse); the `Actions.csv` page lists only the first 19 actions of 2016-01-01 00:00-08:11, not a day |
| Zenodo 10513886 "Use Case Simulation Methodology - Maintal" (CC BY 4.0) | `example_output_data.zip` (HiSIM run of CHR01, a 2-person couple): electricity, heat by residents, number of residents, water; `results-1.0/2.0.zip` hourly per-household profiles | 2 persons, household totals, hourly; no actions or devices |
| Zenodo 20342479 "Synthetic load and PV generation profiles ... (LPG-derived)" (CC BY 4.0, 66 MB) | 2,276 household load profiles | 15-minute household totals, no persons or devices |
| Zenodo 6304843 "LoadProfileGenerator v10.8" (CC BY 4.0) | program archives (core/linux/windows zips, source) | the program, not results; running it is off the table |
| github.com/FZJ-IEK3-VSA/LoadProfileGenerator (MIT) | source, `profilegenerator-latest.db3` (56 MB SQLite: templates, affordances, device time profiles) | model parameters, no simulated day |
| github.com/AlvaroGonzalez05/tfg `data_dqn/data_lpg/` | an LPG 10.x run of CHS01 (Egon 45, Hella 40, Justus 15, Lucia 11): `Results/DeviceProfiles.HH1.Electricity.csv` (273 MB), water device profiles, reports | no licence on the repo (all rights reserved by default), every file is a Git LFS pointer, and there is no actions/locations export (`Results.HH1.sqlite` is not in the repo) |
| GitHub code search for LPG export file names (`Actions.HH1`, `ActionsPerStep`, `DeviceActivationsDetailed`, `ActivityPercentage.HH1.csv`, `LocationStatistics.HH1.csv`, `TotalsPerDevice`) | only the tfg repo above and LPG/pylpg source files | - |
| Figshare API, OSF search, web search ("LoadProfileGenerator results CHR", "predefined households load profiles LPG"), bigdata.seas.gwu.edu dataset 37 | GWU entry only points back to the LPG download page | no LPG result sets found |

Statistics fallback (outcome 3) was not taken: the only per-person LPG statistics found are charts in the PDF, and the CSV files are household totals, so start times and durations per activity cannot be read without guessing activities from water and power draws.

### How a human produces the day with the real LPG

Either, with pylpg (it downloads and runs the LPG binary, so on a machine where that is acceptable), CHR14 matches three adults:

```
uv run --with pylpg python -c "from pylpg import lpg_execution, lpgdata; from pylpg.lpgpythonbindings import CalcOption; lpg_execution.execute_lpg_single_household(2024, lpgdata.Households.CHR14_3_adults_Couple_30_64_years_both_at_work_Senior_at_home, lpgdata.HouseTypes.HT23_No_Infrastructure_at_all, startdate='2024-03-05', enddate='2024-03-06', random_seed=42, resolution='00:01:00', calc_options=[CalcOption.ActionsEachTimestep, CalcOption.LocationsEntries, CalcOption.DeviceActivations, CalcOption.DeviceProfilesIndividualHouseholds, CalcOption.TotalsPerDevice])"
```

or in the LPG GUI (Windows): Calculation tab, household template "CHR14 3 adults: Couple, 30- 64 years, both at work + Senior at home", house type "HT23 No Infrastructure at all", start 05.03.2024, end 06.03.2024 (a Tuesday), external resolution 00:01:00, random seed 42, output options "Actions each timestep", "Locations", "Device activations", "Device profiles (individual households)", "Totals per device"; calculate.

Drop the whole result folder (`Results.HH1.sqlite`, `Results/DeviceProfiles.HH1.*.csv`, `Reports/*.csv`) into `data/raw/lpg/run/`. An importer would map Hanna/Michael/Wilma to Ava/Ben/Cleo, read the per-person actions (person, time step, affordance) and locations from `Results.HH1.sqlite` plus the device activations, and write a compact extract to `engine/artifacts/twin/` behind `HOMEOSTAT_TWIN_DAY=lpg`.
