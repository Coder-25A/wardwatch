# WardWatch

**Monsoon and civic issue reporting for one city ward in India.**

> Last monsoon, my ward's drainage WhatsApp group was just photos and rumours.
> Which drain was blocked? Was it already reported? Nobody knew.

WardWatch gives a ward one shared, simple list. Any resident can report a
**flooded drain, pothole, uncleared garbage or broken streetlight** with a short
description, the area or a landmark, and an optional GPS point. Anyone can open the list
and see what is already reported, so the ward office and volunteers see one clean
picture instead of 300 forwarded photos.

Built for the AWS Builder Center hackathon **"Let the Agent Review you"**: I ran the
Agent Toolkit `aws-well-architected-review` skill on this project, implemented one of
its recommendations, and measured the before and after.

## Architecture

```
 Browser (frontend/index.html)
        |
        v
 Amazon API Gateway (REST API, stage "prod", CORS on)
   |                         |
 POST /reports            GET /reports  (public)
   |                         |
 Lambda create_report     Lambda list_reports
 (Python 3.12, arm64)     (Python 3.12, arm64)
 write-only IAM policy    read-only IAM policy
   \                         /
    v                       v
  Amazon DynamoDB table (on-demand, encrypted at rest)
```

Everything is defined in `template.yaml` (AWS SAM). It runs in **ap-southeast-2 (Sydney)**,
the Region of my AWS Free plan project, and costs a few cents of free credits at most.

### What is already done well
* **Encryption at rest** on the DynamoDB table (SSE with the AWS managed key).
* **Least privilege:** the POST function can only write to this one table, the GET
  function can only read it. No wildcards on data.
* **Input validation:** fixed category list, 500 character description limit, length
  limits on area and landmark, lat/lng range checks, 4 KB body limit. Text in Indian
  scripts (Hindi, Telugu...) is kept intact; only control characters are stripped.
* **Structured JSON logs** with request ids, and **7 day log retention**.
* **Infrastructure as code** plus **unit tests** that run without AWS (`moto`).

### The weak spot (the "before")
`GET /reports` is public and runs a table Scan on every call, and the API has **no
throttling**. One script can hammer it, and every call costs API Gateway, Lambda and
DynamoDB money. Anyone can also spam `POST /reports`.

### The fix (the "after"): cache the reads, limit the writes
> The obvious fix (rate limits) would block residents during the exact flood they need
> the app for.

So instead of a rate limit on the public list:

```
 Residents --> CloudFront (30 s cache for GET /reports, *.cloudfront.net, no WAF/ACM)
                   |  cache miss / POST
                   v
              API Gateway  (POST /reports: 2 req/s, burst 5 | backstop on raw URL: 10/s, burst 20)
                   v
              Lambda --> DynamoDB
```

* A rush of readers is served from the CloudFront cache: in my test **no 429s for residents**,
  92 of 100 requests were cache hits and Lambda ran only 9 times instead of once per visit.
* Spam on `POST /reports` is slowed by an API Gateway limit. This limit is approximate:
  in a 60-request spam test only 8 got a 429. AWS WAF rate limiting is the stronger next step.
* Trade-off: the public list can be **up to 30 seconds old** (the form shows your own new
  report immediately). Full details, measurements and other limitations: `FIX.md`.

## API

| Method | Path | Body / query | Returns |
|---|---|---|---|
| POST | `/reports` | `{"category","description","area","landmark?","lat?","lng?"}` | `201` + saved report |
| GET | `/reports` | `?limit=1..100&next=<token>` | `200` + `{"items","count","next?"}` (each page sorted newest first) |

Categories: `flooded_drain`, `pothole`, `garbage`, `streetlight`.

## Project layout

```
template.yaml          SAM template (all AWS resources)
src/                   Lambda code
  create_report.py     POST /reports
  list_reports.py      GET /reports (Scan + pagination)
  wardwatch_common.py  shared helpers (responses, CORS, table, limits)
tests/                 pytest unit tests (moto, no AWS needed)
scripts/burst_test.py  concurrent GET/POST burst test: status counts, p50/p95, CloudFront Hit/Miss
scripts/seed_reports.py  adds 4 sample reports
scripts/count_lambda_runs.py  counts Lambda runs during a saved burst (CloudWatch)
scripts/delete_test_reports.py  removes the "Burst test report" items after spam tests
scripts/cleanup_test_reports.py lists (or with --delete removes) leftover burst-test reports
frontend/index.html    simple page to view and submit reports
fix/template-after.yaml  the complete "after" template (CloudFront + throttling)
evidence/              burst test results (safe to commit)
FIX.md                 the "after" change, story, trade-offs and cost estimate
```

## Run the tests

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -v
```

## Deploy

With the Python 3.12 venv active: `sam build`, then
`sam deploy --guided --region ap-southeast-2`.

## Results (measured)

Demo video (2:21): https://www.youtube.com/watch?v=IYWTkTKwfCw

Compare the code: [`before...after`](https://github.com/Coder-25A/wardwatch/compare/before...after)

Review finding fixed: **F-01 (High): "No throttle or inspection on the public API"**, from the
Agent Toolkit Well-Architected Review skill run in Cursor.

Residents' rush: 100 `GET /reports`, 8 at a time (files in `evidence/`):

| Run | 200 / 429 | Cache Hit / Miss | p50 | p95 | Total time |
|---|---|---|---|---|---|
| Before, raw API (`burst-before.json`) | 100 / 0 | n/a | 1279.0 ms | 4064.8 ms | 19.78 s |
| After, CloudFront, saved run (`burst-after-cdn.json`) | 100 / 0 | 92 / 8 | 55.6 ms | 1345.3 ms | 3.93 s |
| After, CloudFront, run shown in video | 100 / 0 | 92 / 8 | 215.6 ms | 3680.5 ms | 6.38 s |

* List-Lambda runs during the saved after rush (CloudWatch): **9** for 100 requests.
* Numbers vary from run to run; both after runs are much faster than before.

Spam on `POST /reports`, 8 at a time:

| Run | 201 / 429 |
|---|---|
| Before, 30 POSTs (`post-spam-before.json`) | 30 / 0 |
| After, 30 POSTs right after deploy (`post-spam-after.json`) | 30 / 0 |
| After, 30 POSTs (`post-spam-after2.json`) | 29 / 1 |
| After, 60 POSTs (`post-spam-after3.json`) | 52 / 8 |

API Gateway throttling is approximate, so the POST limit only partly blocks spam.
AWS WAF rate-based rules would enforce it strictly, but WAF is not free.

## Clean up

`sam delete --stack-name wardwatch --region ap-southeast-2 --profile wardwatch`
