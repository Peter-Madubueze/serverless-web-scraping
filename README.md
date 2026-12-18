# Serverless Web Scraping

A small AWS serverless project that scrapes a public practice catalogue, extracts structured book listings, and stores the results as JSON in Amazon S3.

The Lambda function fetches [Books to Scrape](https://books.toscrape.com/) once per run. That site is published as a sandbox for scraping practice. Each request uses an identifying User-Agent, a timeout, and a hard cap of one catalogue page (20 books).

## Architecture

```text
EventBridge schedule (once per day)
            |
            v
   AWS Lambda (Python 3.12)
            |
            |  HTTPS GET, one page
            v
   https://books.toscrape.com/
            |
            |  parse title, price, availability, rating, URL
            v
   Private S3 bucket (JSON object per run)
```

| Component | Role |
| --- | --- |
| `src/app.py` | Lambda handler. Reads configuration, runs the scrape, writes results. |
| `src/scraper.py` | Fetches the allowed page and parses book listings with Beautiful Soup. |
| `template.yaml` | AWS SAM template for the function, S3 bucket, schedule, logs, and IAM. |
| Amazon EventBridge | Invokes the function once per day. |
| Amazon S3 | Stores each scrape as a JSON object under the `scrapes/` prefix. |
| Amazon CloudWatch Logs | Keeps function logs for 14 days. |

The function is limited to `books.toscrape.com`. Other hosts are rejected so the Lambda cannot be used as an open fetcher.

## What gets stored

Each run writes one JSON object similar to:

```json
{
  "source_url": "https://books.toscrape.com/",
  "scraped_at": "2026-12-18T21:00:00+00:00",
  "item_count": 20,
  "books": [
    {
      "title": "A Light in the Attic",
      "price": { "raw": "£51.77", "amount": 51.77, "currency": "GBP" },
      "availability": "In stock",
      "in_stock": true,
      "rating": 3,
      "product_url": "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    }
  ]
}
```

The object key looks like `scrapes/books-2026-12-18T210000Z.json`.

## Repository layout

```text
.
├── src/
│   ├── app.py              # Lambda handler
│   ├── scraper.py          # HTTP fetch and HTML parsing
│   └── requirements.txt    # Runtime dependencies packaged with the function
├── tests/
│   ├── fixtures/catalogue.html
│   └── test_scraper.py
├── events/schedule.json    # Sample EventBridge payload for local runs
├── scripts/run_local.py    # Local runner that writes JSON under ./output
├── template.yaml           # AWS SAM deployment template
├── requirements.txt        # Runtime plus local test dependencies
└── README.md
```

## Prerequisites

- Python 3.12
- pip
- AWS CLI configured with credentials that can deploy CloudFormation/SAM stacks (only needed when you choose to deploy)
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) (only needed when you choose to deploy)
- An AWS account and permission to create Lambda, S3, IAM, EventBridge, and CloudWatch Logs resources

This repository does not contain AWS access keys. Use the AWS CLI credential chain (`aws configure`, environment variables, or an IAM role).

## Local setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Local testing

Run the unit tests and the live fetch of the public practice page:

```bash
pytest -q
```

The live test makes a single polite request to `https://books.toscrape.com/`.

Run the handler locally without AWS. Results are written under `./output`:

```bash
python scripts/run_local.py
```

You can also invoke the handler module directly:

```bash
LOCAL_OUTPUT_DIR=./output PYTHONPATH=src python src/app.py
```

To exercise the handler with the sample schedule event:

```bash
LOCAL_OUTPUT_DIR=./output PYTHONPATH=src python -c "import json, pathlib; from app import lambda_handler; print(lambda_handler(json.loads(pathlib.Path('events/schedule.json').read_text()), None))"
```

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `TARGET_URL` | `https://books.toscrape.com/` | Catalogue page to scrape. The host must be `books.toscrape.com`. |
| `RESULTS_BUCKET` | set by the SAM template | Destination S3 bucket. Required when the code runs in Lambda. |
| `RESULTS_PREFIX` | `scrapes` | S3 key prefix for result objects. |
| `LOCAL_OUTPUT_DIR` | unset | If set, write JSON to this local directory instead of S3. |

SAM parameters:

| Parameter | Default | Purpose |
| --- | --- | --- |
| `TargetUrl` | `https://books.toscrape.com/` | Injected into the function as `TARGET_URL`. |
| `ResultsPrefix` | `scrapes` | Injected into the function as `RESULTS_PREFIX`. |

The handler also accepts an optional `target_url` field on the invocation event. The same host allow-list still applies.

## Deployment

Do not commit credentials. Confirm the AWS CLI is using the intended account:

```bash
aws sts get-caller-identity
```

Build and deploy with SAM:

```bash
sam build
sam deploy --guided
```

Suggested answers for the guided prompts:

- Stack name: `serverless-web-scraping`
- AWS Region: a region you already use, for example `us-east-1`
- Confirm changes before deploy: yes
- Allow SAM CLI IAM role creation: yes
- Save arguments to `samconfig.toml`: yes

For later deploys:

```bash
sam build
sam deploy
```

The stack creates:

- A private, encrypted S3 bucket with public access blocked
- A Python 3.12 Lambda function
- An execution role that can write objects only under the results prefix
- A daily EventBridge schedule
- A CloudWatch Logs group with 14-day retention

### Invoke after deploy

Replace the function name with the `ScraperFunctionName` output from the stack:

```bash
aws lambda invoke \
  --function-name serverless-web-scraping-scraper \
  --payload '{}' \
  --cli-binary-format raw-in-base64-out \
  response.json

cat response.json
```

List stored results:

```bash
aws s3 ls s3://BUCKET_NAME/scrapes/
```

## IAM permissions

The function role is intentionally narrow:

- `s3:PutObject` on `arn:aws:s3:::RESULTS_BUCKET/scrapes/*`
- CloudWatch Logs permissions added by SAM for the function log group

The bucket uses default AES-256 encryption, and the function requests SSE-S3 on each upload. The bucket policy denies non-TLS access. The function does not receive `s3:GetObject`, `s3:DeleteObject`, or `s3:ListBucket`.

## Polite scraping

- The target is a public demo site built for scraping practice.
- Each invocation downloads one page.
- The daily schedule keeps request volume low.
- Requests send a descriptive User-Agent and a 15-second timeout.
- The parser reads at most 20 listings from that page.

## Cleanup

Remove the stack and the resources it created:

```bash
aws s3 rm s3://BUCKET_NAME --recursive
sam delete --stack-name serverless-web-scraping
```

Empty the results bucket before deleting the stack if SAM reports that the bucket is not empty.

## License

This sample is provided for education and portfolio demonstration. Respect the target site's terms and keep scrape volume low if you adapt it to another public page.
