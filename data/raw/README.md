# Raw data

Put the UCI **Online Retail II** file here as `online_retail_II.csv` (or the zip that contains it).
It is not committed (95 MB). `make load` runs `scripts/prepare_data.py`, which looks for
`data/raw/online_retail_II.csv`, then any `data/raw/*.zip`, then the path in the
`RETAIL_ZIP` environment variable.

Source: Daqing Chen, *Online Retail II*, UCI Machine Learning Repository (CC BY 4.0),
https://archive.ics.uci.edu/dataset/502/online+retail+ii
