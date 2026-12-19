# GST reconciliation review, Sprint 1

Base revision: e1026f5f89995aa9ec02b00b71bdd0e42f89139d.

## Scope

The existing multipart CSV upload remains the source of new runs. The review adapter accepts its wrapped response and the canonical reconciliation response. It validates the selected client and accounting period, keeps evidence and exact decimal strings, and uses the finding ID to open the existing review drawer. The old record table and local demo remain available. Canonical finding values are used in the review, drawer, full record table and CSV export when available.

The Gemini handover identified missing evidence fields, wrapper error messages, status normalization, coverage of edge cases and Node TypeScript compatibility. Its actual component files were absent from the handover, so the component and formatter here are an independent implementation using the agreed interface and addressing that feedback.

## Verify

Use Node 24 for native TypeScript tests. The repository dependency lock is unchanged.

```sh
npm ci
npm run typecheck
npm run build
node --test tests/reviewData.test.mjs tests/formatInr.test.mjs
```

For the optional browser regression test, install Playwright in an isolated test environment or use an existing Playwright installation with Chromium. Serve the built frontend at 127.0.0.1:4179 (npm run preview -- --host 127.0.0.1 --port 4179), then run node tests/gst-review-browser.cjs. CA360_TEST_URL and CHROMIUM_PATH optionally override the URL and executable. The browser test intercepts API requests and returns deterministic synthetic fixtures. It does not verify a live deployment.

## Known limits

- The server's saved reconciliation snapshot omits canonical findings. Within the existing synthetic demo, an exact same-run cached result is retained during synchronization. A fresh browser without the full response shows the previous legacy view until a rerun. Durable server-side evidence retrieval, tenant isolation and confidential-data handling belong to the next phase.
- The full backend API, real tax workflows and production deployment have not been certified by these checks. The engine calculation uses the repository's synthetic fixtures. No tax loss or credit conclusion is inferred.
- Browser storage and the current temporary demo deployment are unsuitable for confidential client data. Only synthetic test cases should be used.
- Existing Vite bundle size warning remains.
