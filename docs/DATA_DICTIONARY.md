# Data dictionary: AMPds2 one-day input

Recorded 2026-11-16 (Task 5.1). This project reuses the source contract established and documented in the author's INSE 6640 data dictionary (`~/Documents/6640/output/task-1.1-data-dictionary/DATA_DICTIONARY.md`, 2026-10-17 and 2026-11-06). Every fact below was either rechecked today (marked **checked**) or is carried over from that document with its original source location (marked **6640**).

## Provenance

| Field | Value |
| --- | --- |
| Dataset | AMPds2: The Almanac of Minutely Power dataset (version 2) |
| Dataset DOI | `10.7910/DVN/FIE0S4` (Harvard Dataverse), version 3.1 released 2020-01-16 (**6640**, inspected 2026-10-17) |
| Article | S. Makonin, B. Ellert, I. V. Bajić and F. Popowich, "Electricity, water, and natural gas consumption of a residential house in Canada from 2012 to 2014," *Scientific Data* 3, 160037 (2016), DOI `10.1038/sdata.2016.37` |
| Terms | Creative Commons Attribution 4.0; cite the article (**6640**, Dataverse record) |
| Local file | `data/raw/Electricity_WHE.csv` (untracked; copied unchanged from `~/Downloads/Electricity_WHE.csv`) |
| Size | 76,575,286 bytes (**checked**) |
| SHA-256 | `b33fb7f1e3acf21d8dfe8876102965ec8872a5ce9142a8a400ed29f012a19964` (**checked**: identical to the 6640 record; 6640 also matched the Dataverse v3.1 MD5) |
| Retrieval date | Unknown. File modification time 2026-10-12 is a filesystem observation, not proof of retrieval. |

## Fields used

| Column | Meaning | Unit and convention | Source |
| --- | --- | --- | --- |
| `unix_ts` | Reading time | Unix seconds, UTC; rows one minute apart; a leading `+` marks an algorithmically imputed row | Article p. 6 "Data Records" and online-only Table 4 (**6640**) |
| `P` | Whole-house real power | W. The article's Table 4 mislabels `P` as VAR; the authors' AMPds Table I (EPEC 2013) and the DENT PowerScout 18 manual give W | (**6640**, resolution documented there) |

Header (**checked**): `unix_ts,V,I,f,DPF,APF,P,Pt,Q,Qt,S,St`. No other column is used. `Pt` (cumulative Wh) is deliberately not used.

## Selected day

- Window `[2012-04-01T07:00:00Z, 2012-04-02T07:00:00Z)`, `unix_ts` 1333263600 to 1333350000 exclusive: 1,440 rows (**checked** by the adapter).
- 07:00 UTC is 00:00 America/Vancouver (PDT, UTC-7) on 2012-04-01 (**6640**). So slot `i` of `N` starts at local hour `i * 24 // N`, as the synthetic time-of-use schedule assumes.
- Zero imputed, missing, duplicate, reversed or negative samples in the window (**6640**; **checked**: adapter reports 0 imputed and accepts every row).

## Conversion (pbill.ampds2)

`slot Wh = sum(P over the slot's minutes) / 60`, exact `Fraction` arithmetic, one half-up rounding per slot. This assumes each minute's power applies across that minute; it is an estimate, not a measured energy register.

| Check (**checked** 2026-11-16, `make test-data`) | Value |
| --- | --- |
| First hour (N = 24, slot 0) | 96,515 / 60 = 1,608.58 Wh, rounds to 1,609 Wh (matches 6640) |
| Unrounded day total | 38,352.7 Wh (matches 6640) for N = 24, 96 and 288 |
| Sum of rounded slots | 38,353 Wh (N = 24), 38,353 Wh (N = 96), 38,362 Wh (N = 288); each within N/2 Wh of the unrounded total |
| Source checksum after reading | unchanged |

The N = 288 total differs from the others by 9 Wh because 288 independent roundings accumulate more error; the bound is 0.5 Wh per slot.
