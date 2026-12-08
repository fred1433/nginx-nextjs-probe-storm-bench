# Results

Counted by tools/summarize.py from results/raw/. Local Nginx + Next.js lab. Synthetic traffic.

## Storm requests that reached Next.js

| configuration | addresses | seconds | storm sent | reached Next.js | unknown host | known probes | random paths | legit journeys ok |
|---|---|---|---|---|---|---|---|---|
| baseline | 10 | 90 | 1800 | 1800 | 275/275 | 605/605 | 920/920 | 359/359 |
| baseline | 100 | 90 | 1800 | 1800 | 277/277 | 603/603 | 920/920 | 365/365 |
| baseline | 400 | 90 | 1800 | 1800 | 272/272 | 605/605 | 923/923 | 333/333 |
| shield | 10 | 90 | 1800 | 920 | 0/275 | 0/605 | 920/920 | 362/362 |
| shield | 100 | 90 | 1800 | 920 | 0/277 | 0/603 | 920/920 | 368/368 |
| shield | 400 | 90 | 1800 | 923 | 0/272 | 0/605 | 923/923 | 370/370 |
| shield-njs | 10 | 90 | 1800 | 31 | 0/275 | 0/605 | 31/920 | 370/370 |
| shield-njs | 100 | 90 | 1800 | 293 | 0/277 | 0/603 | 293/920 | 361/361 |
| shield-njs | 400 | 90 | 1800 | 861 | 0/272 | 0/605 | 861/923 | 366/366 |
| shield-njs | 400 | 300 | 6000 | 1156 | 0/895 | 0/2033 | 1156/3072 | 1218/1218 |
| observe | 100 | 90 | 1800 | 1800 | 277/277 | 603/603 | 920/920 | 361/361 |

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
| shield-njs | 400 | 90 | 276/294 | 296/317 | 289/312 |
| shield-njs | 400 | 300 | 373/1016 | 389/1039 | 394/1017 |
| observe | 100 | 90 | 294/294 | 313/313 | 313/313 |

## Legitimate journeys (ok / run), during the storm

| configuration | addresses | seconds | navigation | form | missing-page | well-known | broken-images | shared-address | verified-crawler |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 10 | 90 | 47/47 | 49/49 | 47/47 | 47/47 | 47/47 | 108/108 | 14/14 |
| baseline | 100 | 90 | 47/47 | 49/49 | 47/47 | 47/47 | 48/48 | 111/111 | 16/16 |
| baseline | 400 | 90 | 43/43 | 46/46 | 45/45 | 44/44 | 44/44 | 97/97 | 14/14 |
| shield | 10 | 90 | 47/47 | 48/48 | 47/47 | 47/47 | 47/47 | 110/110 | 16/16 |
| shield | 100 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 113/113 | 16/16 |
| shield | 400 | 90 | 47/47 | 49/49 | 48/48 | 48/48 | 48/48 | 114/114 | 16/16 |
| shield-njs | 10 | 90 | 47/47 | 49/49 | 48/48 | 48/48 | 48/48 | 114/114 | 16/16 |
| shield-njs | 100 | 90 | 47/47 | 47/47 | 48/48 | 47/47 | 48/48 | 108/108 | 16/16 |
| shield-njs | 400 | 90 | 47/47 | 49/49 | 48/48 | 47/47 | 48/48 | 111/111 | 16/16 |
| shield-njs | 400 | 300 | 158/158 | 158/158 | 157/157 | 158/158 | 157/157 | 378/378 | 52/52 |
| observe | 100 | 90 | 47/47 | 48/48 | 48/48 | 47/47 | 48/48 | 109/109 | 14/14 |

## Address memory (njs): time to refusal, fake crawler, forged X-Forwarded-For

shield and observe only mark addresses (would be refused); shield-njs refuses them.

| configuration | addresses | seconds | storm addresses marked or refused | median s | p90 s | fake crawler refused after | fake crawler marked after | forged XFF kept real address | forged XFF given crawler exemption | forged XFF that reached Next.js with the real address |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 10 | 90 | -/- | - | - | never refused | never marked | 93/93 | 0 | 93/93 |
| baseline | 100 | 90 | -/- | - | - | never refused | never marked | 92/92 | 0 | 92/92 |
| baseline | 400 | 90 | -/- | - | - | never refused | never marked | 92/92 | 0 | 92/92 |
| shield | 10 | 90 | 10/10 | 2.5 | 4.5 | never refused | 149 requests (not-found) | 93/93 | 0 | 43/43 |
| shield | 100 | 90 | 99/100 | 20.0 | 45.0 | never refused | 73 requests (not-found) | 92/92 | 0 | 43/43 |
| shield | 400 | 90 | 192/400 | 40.0 | 80.0 | never refused | 73 requests (not-found) | 92/92 | 0 | 43/43 |
| shield-njs | 10 | 90 | 10/10 | 3.5 | 5.0 | 74 requests (18.8 s) | 73 requests (not-found) | 93/93 | 0 | 0/0 |
| shield-njs | 100 | 90 | 99/100 | 25.0 | 50.0 | 150 requests (38.7 s) | 149 requests (not-found) | 92/92 | 0 | 14/14 |
| shield-njs | 400 | 90 | 58/400 | 60.0 | 80.0 | 74 requests (21.0 s) | 73 requests (not-found) | 92/92 | 0 | 39/39 |
| shield-njs | 400 | 300 | 388/400 | 100.0 | 200.0 | 74 requests (21.0 s) | 73 requests (not-found) | 310/310 | 0 | 53/53 |
| observe | 100 | 90 | 99/100 | 20.0 | 45.0 | never refused | 73 requests (not-found) | 92/92 | 0 | 92/92 |

## Shared address with errors (no storm)

One address: a device making errors and two probes on client-a.test, visitors browsing and sending the form on both clients.

| configuration | seconds | device requests | not-found answers | of them page requests | probes at (s) | journeys ok on client-b.test | journeys ok on client-a.test | client-a.test visitor requests refused | memory marked the address on |
|---|---|---|---|---|---|---|---|---|---|
| shield | 60 | 119 | 117 | 39 | 26.5, 28.0 | 53/53 | 25/25 | 0/102 | client-a.test after 28.0 s (signature) |
| shield-njs | 60 | 122 | 57 | 19 | 26.2, 29.3 | 52/52 | 12/25 | 47/95 | client-a.test after 29.3 s (signature) |

## Failed legitimate steps

- none
