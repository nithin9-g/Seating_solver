# Shaadi Seating Solver

Full-stack Indian wedding seating optimization and command center for a **400-seat hall (40 tables × 10 seats)**, architected for **AWS Lambda**, **AWS Step Functions**, **Amazon DynamoDB**, and **AWS Amplify** — with a zero-dependency local fallback mode out of the box.

## Architecture Overview

- **Backend (`/backend`)** — Python 3.12 (zero required packages in local fallback mode; `boto3>=1.34.0` on AWS):
  - `lambda_function.py`: Dual-mode handler serving HTTP routes (`GET /state`, `POST /seed`, `POST /solve`, `POST /import-csv`, `POST /add-family`, `POST /parse-rsvp`, `POST /late-rsvp`, `POST /toggle-lock`, `POST /convert-zone`) with CORS headers **and** AWS Step Functions actions (`{"action": "validate" | "optimize" | "persist"}`).
  - `onboarding.py`: Shared family-level CSV/JSON parser, validator (fail-fast row errors), guest expander (overlapping `elderly + wheelchair` support, VIP propagation), and bidirectional `avoid_families` resolver.
  - `solver.py`: Hybrid Family-Block Bin Packing + 2,000-iteration Simulated Annealing with table-local delta scoring, Family Size Guardrail (auto-splits clans > 10), hard constraint enforcement (`wheelchair -> accessible`, symmetric rival `avoid_guest_ids`, table capacity `<= 10`, `is_locked` immutability), and minimal-disruption `LATE_RSVP` re-solving (`+25` move penalty).
  - `parser.py`: WhatsApp Late RSVP parser using Amazon Bedrock (`USE_BEDROCK=true`) with automatic deterministic regex/NLP fallback.
  - `storage.py`: Single-item DynamoDB persistence (`ShaadiEvents`, PK `eventId`) with optimistic locking (`version`) and recursive `float <-> Decimal` conversion; falls back automatically to `backend/data/local_state.json` when AWS credentials / `DYNAMODB_TABLE` are absent.
  - `seed_data.py`: Deterministic 40-table layout (8 Stage View / VIP, 7 Warm Zone, 4 Accessible, 21 General) and **385 guests** across 58 families (15 buffer seats, **70 elderly**, 16 wheelchair, 47 VIP, 12-member Patel clan, Verma/Sharma + 4 rival pairs).
  - `statemachine.asl.json`: Valid Amazon States Language (ASL) workflow chaining `ValidateInput -> OptimizeSeating -> PersistPlan` with retries and error handling.
  - `local_server.py`: `ThreadingHTTPServer` wrapper on `http://localhost:8000`.
- **Frontend (`/frontend`)** — React 18 + Vite + Tailwind CSS dark obsidian command center:
  - Live metrics bar (`Seated`, `Harmony Score`, `Hard Violations`, `Soft Alerts`, `Last Re-Solve Moves`).
  - Guest & family search bar with glowing cyan rings and dimming of non-matching tables.
  - Zone filter pills (`All`, `Stage View / VIP`, `Warm Zone`, `Accessible`, `Modified`).
  - Interactive 40-table floor plan with occupancy pips, lock/unlock toggles, amber highlights for modified tables, conflict alerts, and a **Table Inspector Modal** with 1-click **Convert to Warm Zone (Add Heater)**.
  - WhatsApp Late RSVP simulator + Move Diff panel + 1-click **Copy Messages** button.

---

## Local Setup & Quick Start

### 1. Run Backend Unit Tests
```bash
python -m unittest discover -s backend/tests -v
```

### 2. Start Local API Server (Port 8000)
```bash
python backend/local_server.py
```

### 3. Start Frontend Dev Server (Port 5173)
```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** and run through the demo flow:
1. Click **Load 385 Wedding Guests** (`Seated: 0/400`, 15 buffer seats).
2. Click **Run Auto-Solver** (`Seated: 385/400`, `0` hard violations, Harmony Score `~86.6/100`).
3. Lock 2 tables (e.g., `T01` and `T09`) via the lock icon.
4. Search `"Verma"` to spotlight Verma ji's table.
5. Click **Simulate Late RSVP (+6 Guests)** (pre-filled with Sharma ji + 5 extra, 2 elders need heater, keep away from Verma ji).
   - Seats climb `385 -> 391/400`, locked tables remain untouched, **0 hard violations**, and the **Warm Zone Conflict Alert** fires (`72 elderly > 70 warm seats`).
6. Filter by **Modified** to isolate touched tables, open the recommended table, and click **Convert to Warm Zone (Add Heater)**.
7. Click **Copy Messages** to copy WhatsApp update alerts.

---

## Production AWS Deployment

### 1. Create DynamoDB Table (`ShaadiEvents`)
```bash
aws dynamodb create-table \
  --table-name ShaadiEvents \
  --attribute-definitions AttributeName=eventId,AttributeType=S \
  --key-schema AttributeName=eventId,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST
```

### 2. Package & Deploy Backend to AWS Lambda (Python 3.12)
```bash
cd backend
zip -r ../shaadi-backend.zip lambda_function.py onboarding.py solver.py parser.py storage.py seed_data.py
cd ..

aws lambda create-function \
  --function-name shaadi-seating-solver \
  --runtime python3.12 \
  --handler lambda_function.lambda_handler \
  --timeout 30 \
  --memory-size 512 \
  --zip-file fileb://shaadi-backend.zip \
  --role arn:aws:iam::<AWS_ACCOUNT_ID>:role/<LAMBDA_EXECUTION_ROLE> \
  --environment "Variables={DYNAMODB_TABLE=ShaadiEvents,USE_BEDROCK=false}"
```
Grant the Lambda execution role:
- `dynamodb:GetItem`, `dynamodb:PutItem` on `table/ShaadiEvents`
- *(Optional)* `bedrock:InvokeModel` if setting `USE_BEDROCK=true`

Create a **Lambda Function URL** (Auth type `NONE` for demo, or front with API Gateway):
```bash
aws lambda create-function-url-config \
  --function-name shaadi-seating-solver \
  --auth-type NONE \
  --cors "AllowOrigins=*,AllowMethods=GET,POST,OPTIONS,AllowHeaders=Content-Type"
```

### 3. Import AWS Step Functions Workflow
Replace `${AWS_REGION}` and `${AWS_ACCOUNT_ID}` in `backend/statemachine.asl.json` and create the state machine in **AWS Step Functions → Create state machine → Write your workflow in code** (Standard or Express), or via CLI:
```bash
aws stepfunctions create-state-machine \
  --name ShaadiSeatingWorkflow \
  --definition file://backend/statemachine.asl.json \
  --role-arn arn:aws:iam::<AWS_ACCOUNT_ID>:role/<STEP_FUNCTIONS_ROLE>
```

### 4. Deploy Frontend to AWS Amplify
1. Push this repo to GitHub/GitLab/CodeCommit.
2. In **AWS Amplify Console → Create new app**, select the repository and set the app root directory to `frontend`.
3. Add environment variable:
   - `VITE_API_URL` = your Lambda Function URL (e.g., `https://<id>.lambda-url.<region>.on.aws`).
4. Build settings:
   - Build command: `npm ci && npm run build`
   - Output directory: `dist`
5. Deploy and share the Amplify URL.
