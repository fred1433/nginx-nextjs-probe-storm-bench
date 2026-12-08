# Results

Counted by tools/summarize.py from results/raw/. Local Nginx + Next.js lab. Synthetic traffic.

## Storm requests that reached Next.js

| configuration | addresses | seconds | storm sent | reached Next.js | unknown host | known probes | random paths | legit journeys ok |
|---|---|---|---|---|---|---|---|---|
| baseline | 10 | 90 | 1800 | 1800 | 275/275 | 605/605 | 920/920 | 369/369 |
| baseline | 100 | 90 | 1800 | 1800 | 277/277 | 603/603 | 920/920 | 369/369 |
| baseline | 400 | 90 | 1800 | 1800 | 272/272 | 605/605 | 923/923 | 366/366 |
| shield | 10 | 90 | 1800 | 920 | 0/275 | 0/605 | 920/920 | 367/367 |
| shield | 100 | 90 | 1800 | 920 | 0/277 | 0/603 | 920/920 | 366/366 |
| shield | 400 | 90 | 1800 | 923 | 0/272 | 0/605 | 923/923 | 358/358 |
| shield-njs | 10 | 90 | 1800 | 31 | 0/275 | 0/605 | 31/920 | 366/366 |
| shield-njs | 100 | 90 | 1800 | 293 | 0/277 | 0/603 | 293/920 | 365/365 |
| shield-njs | 400 | 90 | 1800 | 798 | 0/272 | 0/605 | 798/923 | 367/367 |
| shield-njs | 400 | 300 | 6000 | 1156 | 0/895 | 0/2033 | 1156/3072 | 1214/1214 |
| observe | 100 | 90 | 1800 | 1800 | 277/277 | 603/603 | 920/920 | 360/360 |

## Random paths, by kind (reached Next.js / sent)

| configuration | addresses | seconds | shaped like app routes | extensionless words | files (.xml .json .txt ...) |
|---|---|---|---|---|---|
| baseline | 10 | 90 | 292/292 | 314/314 | 314/314 |
| baseline | 100 | 90 | 294/294 | 313/313 | 313/313 |
| baseline | 400 | 90 | 294/294 | 317/317 | 312/312 |
| shield | 10 | 90 | 292/292 | 314/314 | 314/314 |
| shield | 100 | 90 | 294/294 | 313/313 | 313/313 |
| shield | 400 | 90 | 294/294 | 317/317 | 312/312 |
| shield-njs | 10 | 90 | 11/292 | 11/314 | 9/314 |
| shield-njs | 100 | 90 | 91/294 | 103/313 | 99/313 |
| shield-njs | 400 | 90 | 250/294 | 282/317 | 266/312 |
| shield-njs | 400 | 300 | 373/1016 | 389/1039 | 394/1017 |
| observe | 100 | 90 | 294/294 | 313/313 | 313/313 |

## Legitimate journeys (ok / run), during the storm

| configuration | addresses | seconds | navigation | form | missing-page | well-known | broken-images | shared-address | verified-crawler |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 10 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 114/114 | 16/16 |
| baseline | 100 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 114/114 | 16/16 |
| baseline | 400 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 111/111 | 16/16 |
| shield | 10 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 112/112 | 16/16 |
| shield | 100 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 111/111 | 16/16 |
| shield | 400 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 47/47 | 106/106 | 14/14 |
| shield-njs | 10 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 111/111 | 16/16 |
| shield-njs | 100 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 110/110 | 16/16 |
| shield-njs | 400 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 112/112 | 16/16 |
| shield-njs | 400 | 300 | 158/158 | 157/157 | 157/157 | 159/159 | 156/156 | 375/375 | 52/52 |
| observe | 100 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 47/47 | 108/108 | 14/14 |

## Address memory (njs): time to refusal, fake crawler, forged X-Forwarded-For

| configuration | addresses | seconds | banned / storm addresses | median s to refusal | p90 s | fake crawler refused after | forged XFF kept real address | forged XFF given crawler exemption |
|---|---|---|---|---|---|---|---|---|
| baseline | 10 | 90 | -/- | - | - | never refused | 93/93 | 0 |
| baseline | 100 | 90 | -/- | - | - | never refused | 92/92 | 0 |
| baseline | 400 | 90 | -/- | - | - | never refused | 92/92 | 0 |
| shield | 10 | 90 | -/- | - | - | never refused | 93/93 | 0 |
| shield | 100 | 90 | -/- | - | - | never refused | 92/92 | 0 |
| shield | 400 | 90 | -/- | - | - | never refused | 92/92 | 0 |
| shield-njs | 10 | 90 | 10/10 | 3.0 | 5.0 | 48 requests (13.2 s) | 93/93 | 0 |
| shield-njs | 100 | 90 | 99/100 | 25.0 | 50.0 | 48 requests (14.1 s) | 92/92 | 0 |
| shield-njs | 400 | 90 | 141/400 | 60.0 | 80.0 | 48 requests (14.4 s) | 92/92 | 0 |
| shield-njs | 400 | 300 | 390/400 | 100.0 | 200.0 | 48 requests (16.6 s) | 310/310 | 0 |
| observe | 100 | 90 | 99/100 | 20.0 | 45.0 | never refused | 92/92 | 0 |

## Failed legitimate steps

- none
