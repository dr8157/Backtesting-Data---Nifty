# Refinement study (15-min, SELL option premium)
Train < 2026-07-01 <= Test. avgR / n shown.

| u | ema | exit | filter | all n | all avgR | train avgR | test avgR | test n |
|---|---|---|---|---|---|---|---|---|
| SENSEX | 9 | trail | none | 453 | 0.113 | 0.042 | 0.219 | 181 |
| SENSEX | 9 | trail | entry before 11:30 | 141 | -0.123 | -0.187 | -0.029 | 57 |
| SENSEX | 9 | trail | entry 11:30-13:30 | 200 | 0.291 | 0.187 | 0.472 | 73 |
| SENSEX | 9 | trail | entry after 13:30 | 112 | 0.092 | 0.057 | 0.134 | 51 |
| SENSEX | 9 | trail | VWAP falling (slope<0) | 245 | 0.119 | 0.093 | 0.161 | 93 |
| SENSEX | 9 | trail | VWAP rising (slope>=0) | 208 | 0.106 | -0.022 | 0.281 | 88 |
| SENSEX | 9 | trail | close <0.5 ATR under VWAP | 277 | 0.076 | 0.001 | 0.181 | 115 |
| SENSEX | 9 | trail | close 0.5-1.5 ATR under VWAP | 145 | 0.155 | 0.07 | 0.31 | 51 |
| SENSEX | 9 | trail | close >1.5 ATR under VWAP | 31 | 0.248 | 0.295 | 0.198 | 15 |
| SENSEX | 9 | trail | daily loss cap 2R | 414 | 0.095 | 0.025 | 0.198 | 167 |
| SENSEX | 9 | trail | skip DTE 1 | 352 | 0.163 | 0.075 | 0.296 | 140 |
| SENSEX | 9 | trail | only DTE 0/2 | 187 | 0.226 | 0.105 | 0.415 | 73 |
| SENSEX | 9 | trail | CE only | 218 | 0.222 | 0.2 | 0.251 | 93 |
| SENSEX | 9 | trail | PE only | 235 | 0.012 | -0.092 | 0.186 | 88 |
| SENSEX | 9 | signal | none | 439 | 0.193 | 0.187 | 0.201 | 176 |
| SENSEX | 9 | signal | entry before 11:30 | 141 | -0.082 | 0.013 | -0.222 | 57 |
| SENSEX | 9 | signal | entry 11:30-13:30 | 194 | 0.426 | 0.248 | 0.722 | 73 |
| SENSEX | 9 | signal | entry after 13:30 | 104 | 0.129 | 0.312 | -0.101 | 46 |
| SENSEX | 9 | signal | VWAP falling (slope<0) | 227 | 0.168 | 0.157 | 0.185 | 88 |
| SENSEX | 9 | signal | VWAP rising (slope>=0) | 212 | 0.219 | 0.221 | 0.217 | 88 |
| SENSEX | 9 | signal | close <0.5 ATR under VWAP | 276 | 0.174 | 0.249 | 0.069 | 115 |
| SENSEX | 9 | signal | close 0.5-1.5 ATR under VWAP | 140 | 0.18 | 0.022 | 0.474 | 49 |
| SENSEX | 9 | signal | close >1.5 ATR under VWAP | 23 | 0.493 | 0.642 | 0.357 | 12 |
| SENSEX | 9 | signal | daily loss cap 2R | 385 | 0.185 | 0.179 | 0.194 | 154 |
| SENSEX | 9 | signal | skip DTE 1 | 344 | 0.202 | 0.176 | 0.242 | 136 |
| SENSEX | 9 | signal | only DTE 0/2 | 182 | 0.205 | 0.176 | 0.251 | 70 |
| SENSEX | 9 | signal | CE only | 213 | 0.224 | 0.352 | 0.057 | 92 |
| SENSEX | 9 | signal | PE only | 226 | 0.163 | 0.047 | 0.359 | 84 |
| SENSEX | 20 | trail | none | 387 | 0.096 | 0.058 | 0.15 | 162 |
| SENSEX | 20 | trail | entry before 11:30 | 124 | -0.106 | -0.135 | -0.06 | 49 |
| SENSEX | 20 | trail | entry 11:30-13:30 | 168 | 0.296 | 0.209 | 0.42 | 69 |
| SENSEX | 20 | trail | entry after 13:30 | 95 | 0.007 | 0.048 | -0.041 | 44 |
| SENSEX | 20 | trail | VWAP falling (slope<0) | 207 | 0.137 | 0.121 | 0.16 | 89 |
| SENSEX | 20 | trail | VWAP rising (slope>=0) | 180 | 0.049 | -0.011 | 0.137 | 73 |
| SENSEX | 20 | trail | close <0.5 ATR under VWAP | 249 | 0.01 | -0.019 | 0.05 | 106 |
| SENSEX | 20 | trail | close 0.5-1.5 ATR under VWAP | 135 | 0.248 | 0.191 | 0.335 | 54 |
| SENSEX | 20 | trail | close >1.5 ATR under VWAP | 3 | 0.39 | 0.273 | 0.448 | 2 |
| SENSEX | 20 | trail | daily loss cap 2R | 363 | 0.066 | 0.027 | 0.12 | 150 |
| SENSEX | 20 | trail | skip DTE 1 | 307 | 0.121 | 0.079 | 0.18 | 128 |
| SENSEX | 20 | trail | only DTE 0/2 | 165 | 0.174 | 0.045 | 0.363 | 67 |
| SENSEX | 20 | trail | CE only | 189 | 0.202 | 0.241 | 0.154 | 85 |
| SENSEX | 20 | trail | PE only | 198 | -0.004 | -0.1 | 0.145 | 77 |
| SENSEX | 20 | signal | none | 385 | 0.186 | 0.209 | 0.153 | 159 |
| SENSEX | 20 | signal | entry before 11:30 | 124 | -0.022 | 0.061 | -0.147 | 49 |
| SENSEX | 20 | signal | entry 11:30-13:30 | 166 | 0.389 | 0.221 | 0.625 | 69 |
| SENSEX | 20 | signal | entry after 13:30 | 95 | 0.1 | 0.392 | -0.284 | 41 |
| SENSEX | 20 | signal | VWAP falling (slope<0) | 201 | 0.183 | 0.165 | 0.206 | 86 |
| SENSEX | 20 | signal | VWAP rising (slope>=0) | 184 | 0.189 | 0.254 | 0.089 | 73 |
| SENSEX | 20 | signal | close <0.5 ATR under VWAP | 248 | 0.094 | 0.244 | -0.11 | 105 |
| SENSEX | 20 | signal | close 0.5-1.5 ATR under VWAP | 136 | 0.352 | 0.146 | 0.664 | 54 |
| SENSEX | 20 | signal | close >1.5 ATR under VWAP | 1 | 0.273 | 0.273 | None | 0 |
| SENSEX | 20 | signal | daily loss cap 2R | 343 | 0.135 | 0.146 | 0.117 | 136 |
| SENSEX | 20 | signal | skip DTE 1 | 305 | 0.197 | 0.204 | 0.187 | 125 |
| SENSEX | 20 | signal | only DTE 0/2 | 164 | 0.206 | 0.151 | 0.29 | 65 |
| SENSEX | 20 | signal | CE only | 187 | 0.188 | 0.362 | -0.031 | 83 |
| SENSEX | 20 | signal | PE only | 198 | 0.183 | 0.078 | 0.353 | 76 |
| NIFTY | 9 | trail | none | 470 | -0.062 | -0.008 | -0.14 | 191 |
| NIFTY | 9 | trail | entry before 11:30 | 146 | -0.26 | -0.204 | -0.341 | 60 |
| NIFTY | 9 | trail | entry 11:30-13:30 | 204 | 0.08 | 0.089 | 0.064 | 77 |
| NIFTY | 9 | trail | entry after 13:30 | 120 | -0.06 | 0.06 | -0.207 | 54 |
| NIFTY | 9 | trail | VWAP falling (slope<0) | 236 | 0.03 | 0.139 | -0.13 | 96 |
| NIFTY | 9 | trail | VWAP rising (slope>=0) | 234 | -0.154 | -0.156 | -0.15 | 95 |
| NIFTY | 9 | trail | close <0.5 ATR under VWAP | 279 | -0.121 | -0.065 | -0.204 | 113 |
| NIFTY | 9 | trail | close 0.5-1.5 ATR under VWAP | 170 | 0.023 | 0.1 | -0.089 | 70 |
| NIFTY | 9 | trail | close >1.5 ATR under VWAP | 21 | 0.046 | -0.123 | 0.321 | 8 |
| NIFTY | 9 | trail | daily loss cap 2R | 428 | -0.073 | -0.011 | -0.166 | 170 |
| NIFTY | 9 | trail | skip DTE 1 | 380 | -0.066 | -0.006 | -0.146 | 163 |
| NIFTY | 9 | trail | only DTE 0/2 | 200 | -0.022 | 0.024 | -0.09 | 81 |
| NIFTY | 9 | trail | CE only | 225 | 0.076 | 0.17 | -0.057 | 93 |
| NIFTY | 9 | trail | PE only | 245 | -0.188 | -0.168 | -0.219 | 98 |
| NIFTY | 9 | signal | none | 444 | 0.022 | 0.067 | -0.045 | 179 |
| NIFTY | 9 | signal | entry before 11:30 | 146 | -0.292 | -0.331 | -0.235 | 60 |
| NIFTY | 9 | signal | entry 11:30-13:30 | 193 | 0.207 | 0.184 | 0.243 | 75 |
| NIFTY | 9 | signal | entry after 13:30 | 105 | 0.118 | 0.403 | -0.277 | 44 |
| NIFTY | 9 | signal | VWAP falling (slope<0) | 210 | 0.097 | 0.286 | -0.18 | 85 |
| NIFTY | 9 | signal | VWAP rising (slope>=0) | 234 | -0.046 | -0.129 | 0.077 | 94 |
| NIFTY | 9 | signal | close <0.5 ATR under VWAP | 280 | -0.072 | -0.024 | -0.144 | 112 |
| NIFTY | 9 | signal | close 0.5-1.5 ATR under VWAP | 152 | 0.158 | 0.198 | 0.099 | 62 |
| NIFTY | 9 | signal | close >1.5 ATR under VWAP | 12 | 0.485 | 0.557 | 0.384 | 5 |
| NIFTY | 9 | signal | daily loss cap 2R | 377 | -0.047 | -0.04 | -0.058 | 152 |
| NIFTY | 9 | signal | skip DTE 1 | 355 | 0.002 | 0.042 | -0.054 | 151 |
| NIFTY | 9 | signal | only DTE 0/2 | 193 | -0.007 | 0.056 | -0.103 | 77 |
| NIFTY | 9 | signal | CE only | 214 | 0.071 | 0.128 | -0.011 | 88 |
| NIFTY | 9 | signal | PE only | 230 | -0.024 | 0.012 | -0.078 | 91 |
| NIFTY | 20 | trail | none | 426 | -0.077 | 0.015 | -0.208 | 175 |
| NIFTY | 20 | trail | entry before 11:30 | 135 | -0.215 | -0.183 | -0.262 | 55 |
| NIFTY | 20 | trail | entry 11:30-13:30 | 179 | 0.06 | 0.171 | -0.109 | 71 |
| NIFTY | 20 | trail | entry after 13:30 | 112 | -0.128 | -0.0 | -0.293 | 49 |
| NIFTY | 20 | trail | VWAP falling (slope<0) | 214 | 0.023 | 0.14 | -0.135 | 91 |
| NIFTY | 20 | trail | VWAP rising (slope>=0) | 212 | -0.177 | -0.105 | -0.288 | 84 |
| NIFTY | 20 | trail | close <0.5 ATR under VWAP | 262 | -0.136 | -0.029 | -0.29 | 107 |
| NIFTY | 20 | trail | close 0.5-1.5 ATR under VWAP | 159 | 0.025 | 0.111 | -0.096 | 66 |
| NIFTY | 20 | trail | close >1.5 ATR under VWAP | 5 | -0.227 | -0.674 | 0.445 | 2 |
| NIFTY | 20 | trail | daily loss cap 2R | 385 | -0.078 | 0.025 | -0.239 | 150 |
| NIFTY | 20 | trail | skip DTE 1 | 346 | -0.096 | -0.006 | -0.215 | 150 |
| NIFTY | 20 | trail | only DTE 0/2 | 185 | -0.059 | 0.017 | -0.168 | 76 |
| NIFTY | 20 | trail | CE only | 205 | 0.067 | 0.262 | -0.192 | 88 |
| NIFTY | 20 | trail | PE only | 221 | -0.21 | -0.2 | -0.225 | 87 |
| NIFTY | 20 | signal | none | 414 | 0.046 | 0.157 | -0.112 | 171 |
| NIFTY | 20 | signal | entry before 11:30 | 135 | -0.287 | -0.309 | -0.254 | 55 |
| NIFTY | 20 | signal | entry 11:30-13:30 | 174 | 0.302 | 0.456 | 0.074 | 70 |
| NIFTY | 20 | signal | entry after 13:30 | 105 | 0.049 | 0.263 | -0.225 | 46 |
| NIFTY | 20 | signal | VWAP falling (slope<0) | 204 | 0.16 | 0.355 | -0.096 | 88 |
| NIFTY | 20 | signal | VWAP rising (slope>=0) | 210 | -0.065 | -0.024 | -0.129 | 83 |
| NIFTY | 20 | signal | close <0.5 ATR under VWAP | 256 | 0.006 | 0.172 | -0.237 | 104 |
| NIFTY | 20 | signal | close 0.5-1.5 ATR under VWAP | 155 | 0.111 | 0.139 | 0.071 | 65 |
| NIFTY | 20 | signal | close >1.5 ATR under VWAP | 3 | 0.105 | -0.574 | 0.445 | 2 |
| NIFTY | 20 | signal | daily loss cap 2R | 351 | 0.015 | 0.14 | -0.178 | 138 |
| NIFTY | 20 | signal | skip DTE 1 | 334 | 0.009 | 0.106 | -0.117 | 146 |
| NIFTY | 20 | signal | only DTE 0/2 | 180 | 0.051 | 0.173 | -0.125 | 74 |
| NIFTY | 20 | signal | CE only | 203 | 0.1 | 0.228 | -0.072 | 87 |
| NIFTY | 20 | signal | PE only | 211 | -0.006 | 0.092 | -0.154 | 84 |