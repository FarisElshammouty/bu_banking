# Mutation Testing — ChaseGuard

Mutation testing measures *test effectiveness*. A high line/branch coverage
number only means the test suite *executes* the code. Mutation testing
asks the harder question: **if we make a tiny change to the code, does any
test actually catch it?** Mutants that slip past the suite are bugs
waiting to happen.

We use two tools:

- **`mutmut`** for Django backend code (Python)
- **`Stryker`** for React frontend code (JavaScript)

## Backend — mutmut

### One-time setup

```bash
pip install -r requirements-mutation.txt
```

### Run

```bash
./run_mutation_tests.sh            # full run (can take 10-30 min)
./run_mutation_tests.sh results    # summary of survivors
./run_mutation_tests.sh show 42    # inspect mutant #42
./run_mutation_tests.sh html       # generate HTML report in html/
```

### What's mutated

Configured in `setup.cfg`. We target the money-moving & auth-critical
paths first:

- `banking/serializers.py` — transfer, deposit, round-up logic
- `banking/tasks.py` — scheduled payment processor
- `banking/statements.py` — PDF balance math
- `accounts/serializers.py` — login + JWT + 2FA payload handling
- `accounts/views_2fa.py` — TOTP enrol/verify/disable
- `accounts/validators.py` — password complexity
- `fraud/engine.py`, `fraud/rules.py` — risk scoring
- `analytics/services.py` — budget threshold alerts
- `notifications/models.py` — `notify()` helper

### Interpreting results

mutmut prints one of four outcomes per mutation:

| Result | Meaning |
|---|---|
| ✅ **killed** | A test caught the mutation — the suite is strong here |
| ❌ **survived** | No test caught it — **write a new test** |
| ⏱ **timeout** | Mutation caused an infinite loop (killed by timeout) |
| 🤷 **suspicious** | Test output was different but tests still passed — investigate |

Goal: **≥ 80% mutation score** on the money-moving paths.
A single unkilled mutation in `TransferSerializer.create()` is worth
more than 100 killed mutations anywhere else.

## Frontend — Stryker

### One-time setup

```bash
cd frontend
npm install
```

`@stryker-mutator/core`, `@stryker-mutator/jest-runner`, and
`@stryker-mutator/typescript-checker` are declared as `devDependencies`.

### Run

```bash
cd frontend
npx stryker run
```

Configured in `stryker.config.mjs`. Targets:

- `src/services/api.js` — API client
- `src/context/AuthContext.js` — JWT handling + OTP challenge flow
- `src/components/NotificationBell.js` — real-time notifications
- `src/pages/LoginPage.js`, `src/pages/TransferPage.js` — critical user flows

### HTML report

After a run, open `reports/mutation/mutation.html` in a browser for a
side-by-side diff of every mutation.

## When to run

- **Every pull request** that touches a file in the mutation target list
  — GitHub Actions workflow `mutation-testing.yml` runs on those PRs.
- **Weekly** on the `main` branch against the full target list.

## Interpreting the CI badge

Badge colour thresholds (configured in `.github/workflows/mutation-testing.yml`):

- 🟢 ≥ 80% — healthy
- 🟡 60–79% — acceptable
- 🔴 < 60% — investigate; weak tests on critical code
