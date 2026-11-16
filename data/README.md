# Data

Source files are not tracked (size and licence). To reproduce:

1. Download `Electricity_WHE.tab` from AMPds2, Harvard Dataverse, DOI `10.7910/DVN/FIE0S4`, version 3.1, and save it as `data/raw/Electricity_WHE.csv`.
2. Check: `shasum -a 256 data/raw/Electricity_WHE.csv` must print `b33fb7f1e3acf21d8dfe8876102965ec8872a5ce9142a8a400ed29f012a19964`.
3. Run `make test-data`.

Never edit the source file. Details and provenance: `docs/DATA_DICTIONARY.md`.
