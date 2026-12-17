# BMTC bus-position scraper (Cloudflare Worker)

Logs live BMTC bus positions once a minute for 21 busy routes, so we can later
work out **observed bus speeds** along corridors and join them to the road tiers
and hexes on the map.

- Source: the BMTC mobile app API (`SearchByRouteDetails_v4`), the same call used by
  [traffic-kowshik/traffic-data-bengaluru](https://github.com/traffic-kowshik/traffic-data-bengaluru)
  (Apache-2.0). Unofficial API with no published terms: keep the rate low and use the
  data for analysis, not raw republishing.
- Output: R2 bucket `bmtc-pings`, one file per minute at
  `pings/YYYY-MM-DD/HHMM.ndjson.gz` (UTC). Each line is one bus ping:
  `polled_at, route_id, dir, route_no, vehicle_id, vehicle_no, lat, lon, heading,
  ts (bus's own report time, IST), stale_flag, current_stop_id, trip_start, service_type`.
- Size: about 1 KB gzipped per minute in testing on the sample response (~150 buses),
  so roughly 2 MB a day. Well inside R2's free 10 GB.

## One-time setup (on your Mac)

```bash
npm install -g wrangler          # or use npx wrangler ... below
wrangler login                   # opens the browser to authorise your Cloudflare account
cd bengaluru-hex-map/bus-scraper
wrangler r2 bucket create bmtc-pings
wrangler deploy
```

R2 must be enabled once on the account (dashboard > R2 > enable; the free tier is
enough, though Cloudflare asks for a payment method).

## Check it is working

```bash
wrangler tail bmtc-bus-scraper   # shows one log line a minute
```

A healthy line looks like
`{"polledAt":"...","routes_ok":21,"pings":140,"errors":[]}`.

- `errors` full of `HTTP 403` or timeouts: BMTC is blocking Cloudflare's IPs. Fall back
  to running the scraper on the Mac or a small Indian VPS.
- `Exceeded CPU time limit`: the free Workers plan allows 10 ms CPU per run, and
  parsing 21 route responses can go over that. Either switch to Workers Paid
  ($5/month, 30 s CPU) or cut `ROUTE_IDS` in `src/index.js`.
- `pings: 0` late at night is normal (few buses running).

List what has been saved:

```bash
wrangler r2 object get bmtc-pings/pings/2026-12-18/0930.ndjson.gz --file=sample.ndjson.gz --remote
```

## Stop it

Delete the `[triggers]` block from `wrangler.toml` and `wrangler deploy` again, or
`wrangler delete bmtc-bus-scraper`. The data stays in R2 until you delete the bucket.
