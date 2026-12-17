# Optional Paddle e-book checkout

Paddle is an additional provider. Kashier and PayPal retain their existing
availability, prices, signed exchange quotes and callbacks. Without complete
Paddle configuration, no Paddle button is displayed and Paddle order creation
is rejected before an order is inserted.

## Merchant prerequisites

Before activation, complete Paddle identity/business verification, approval of
`tabobooks.com`, and approval of the **eBook** tax category. A SaaS approval is
not an approval of e-books. Obtain confirmation that the proposed titles are
eligible under Paddle's acceptable-use policy. A tax-category approval alone
does not establish catalog/content eligibility.

Only explicitly approved title-to-product mappings may be configured in
`PADDLE_LIVE_PRODUCT_IDS`. Never add a title to bypass a content review, describe
an e-book as SaaS, or route a cart containing an unmapped title through Paddle.
Existing payment choices remain available for the rest of the store.

## Configuration and rollout

1. Test a separate Paddle sandbox account and isolated synthetic store first.
   Use `PADDLE_MODE=test`, `TABO_ENV=paddle-sandbox`, a non-production HTTPS
   `TABO_PUBLIC_URL`, and sandbox credentials. The application refuses to use
   sandbox credentials on TABO's production domains.
2. Apply **only** `20261217202000_optional_paddle_events.sql` when enabling the
   optional provider. It adds a private journal and backend-only atomic RPC;
   it does not replace existing payment RPCs or storage/download policies.
   Set `TABO_PADDLE_SCHEMA_READY=1` only after the migration succeeds.
3. Create a least-privilege API key for transaction reads and writes, a public
   client-side token, and a notification destination for
   `transaction.completed`, `adjustment.created`, and `adjustment.updated`.
   The destination is `/api/paddle/webhook`. Store its signing secret only on
   the backend. Do not publish any API key or signing secret in frontend code,
   logs, a PR, or a message. The client-side token is intentionally public.
4. Set the approved default payment link to
   `https://tabobooks.com/paddle-checkout.html`. The ordinary customer link
   includes a private status key and additionally requires the existing
   checkout-session cookie. Paddle's default `_ptxn` link resolves through
   the same server check and also requires that original cookie; a transaction
   ID alone cannot expose the pending-order link or start checkout. After
   verification the URL is normalized before SDK initialization to avoid
   opening the checkout twice.
5. Test actual sandbox checkout, signed event delivery and safe refund/dispute
   handling with synthetic PDFs. Set `TABO_PADDLE_CAPABILITY_VERIFIED=1` only
   after these external sandbox checks, rather than inferring it from mocks.
6. Recreate the approved product mappings and credentials in the live account.
   Set `PADDLE_MODE=live` and `TABO_PADDLE_LIVE_APPROVED=1` only after merchant,
   domain, category and title eligibility approval. Enable new checkouts last
   using `TABO_PADDLE_ENABLED=1`. Until then, preserve existing gateways.

API credentials are mode-specific. The matching variables are
`PADDLE_{SANDBOX|LIVE}_API_KEY`, `CLIENT_TOKEN`, `WEBHOOK_SECRET` and
`PRODUCT_IDS`. `PRODUCT_IDS` is a JSON object such as
`{"book25":"pro_<26 lowercase letters/digits>"}`. Product IDs must be unique
per title. Missing or malformed configuration fails closed.

## Pricing and payment proof

Paddle charges USD, including for an Egyptian visitor who chooses this provider.
The button and payment page disclose the exact USD amount before payment.
Egyptian EGP prices and Kashier charges are unaffected. Server-side catalog,
quantity discounts and curated bundles calculate the total; no browser price
is accepted. Cart savings are allocated across one-time prices for approved
catalog products, in integer cents, with `tax_mode=internal`. The complete
sum is checked against the saved order before fulfilment.

The order snapshots the Paddle product IDs in its existing pricing-quote JSON.
Editing the active mappings therefore cannot silently rebind an older payment.
Before granting access, the authenticated API response must match the saved
transaction, order reference, product IDs, quantities, prices, USD total,
one-time billing, e-book category and captured payments. Verified customer
credit plus captured cash must settle exactly the saved total, with zero
remaining balance and no additional credit generated. Adjustments suspend
access for review. Browser events merely return to the pending page.

The webhook verifies HMAC-SHA256 against the original bounded request bytes,
including the signed timestamp, and accepts up to five rotation signatures.
Its timestamp window is 300 seconds. HTTP bodies are capped at 256 KiB for
this endpoint; provider responses at 1 MiB, with a four-second timeout and no
redirects or automatic transaction-creation retries. A durable SQL journal
handles duplicate or concurrent delivery and prohibits restoring access after
a refund/credit/dispute notice. Disabling new Paddle checkout does not discard
signed callbacks for previously created orders.

Checkout and download cookies, protected PDF delivery, buyer stamps, receipt
outboxes and the two-download limit use the existing implementations. Paddle
origins are added to CSP only on its dedicated checkout page. Existing page
policies and the prohibition on client-issued entitlement grants remain.

## Verification

Python HTTP/client tests and a JavaScript VM exercise synthetic payloads,
signatures, tampering, currency disclosure, browser-cookie binding and SDK
callbacks without contacting a merchant. PostgreSQL integration tests execute
the real migration and check privacy, duplicate/concurrent events, terminal
review states and the two-download limit. Actual Paddle sandbox payment and
delivery remain distinct merchant-configuration checks required before live
activation. No synthetic webhook or malformed file is sent to production.
