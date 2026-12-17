// Polls the BMTC app API once a minute for live bus positions on a fixed set
// of routes and stores only the slim pings (one gzipped NDJSON file per run)
// in R2 at pings/YYYY-MM-DD/HHMM.ndjson.gz (UTC).
//
// Route ids: the 20 busiest routes chosen by traffic-kowshik/traffic-data-bengaluru
// (task_fetch_route_details_v2), plus 3796 (210-N), which we checked on 2026-12-17.

const API = "https://bmtcmobileapi.karnataka.gov.in/WebAPI/SearchByRouteDetails_v4";
const ROUTE_IDS = [
  1066, 1100, 995, 1558, 1659, 1387, 1508, 1086, 1133, 1732,
  1507, 1324, 1705, 1109, 1419, 8543, 1173, 2802, 1164, 2254, 3796,
];
const HEADERS = {
  "Content-Type": "application/json",
  "deviceType": "WEB",
  "lan": "en",
  "User-Agent": "bengaluru-bus-speed-research/0.1 (personal, non-commercial)",
};

// "04-10-2025 18:38:27" (IST) -> "2025-10-04T18:38:27+05:30"
function istToIso(s) {
  const m = /^(\d{2})-(\d{2})-(\d{4}) (\d{2}:\d{2}:\d{2})$/.exec(s || "");
  return m ? `${m[3]}-${m[2]}-${m[1]}T${m[4]}+05:30` : null;
}

async function fetchRoute(routeId) {
  const res = await fetch(API, {
    method: "POST",
    headers: HEADERS,
    body: JSON.stringify({ routeid: routeId, servicetypeid: 0 }),
  });
  if (!res.ok) throw new Error(`route ${routeId}: HTTP ${res.status}`);
  return res.json();
}

function slimPings(routeId, body, polledAt) {
  const out = [];
  for (const dir of ["up", "down"]) {
    const d = body?.[dir];
    if (!d) continue;
    const routeNo = d.data?.[0]?.routeno ?? null;
    const dirRouteId = d.data?.[0]?.routeid ?? null;
    for (const v of d.mapData ?? []) {
      out.push({
        polled_at: polledAt,
        route_id: routeId,
        dir,
        dir_route_id: dirRouteId,
        route_no: routeNo,
        vehicle_id: v.vehicleid,
        vehicle_no: v.vehiclenumber,
        lat: v.centerlat,
        lon: v.centerlong,
        heading: v.heading,
        ts: istToIso(v.lastrefreshon),
        stale_flag: v.lastreceiveddatetimeflag,
        current_stop_id: v.currentlocationid,
        trip_start: v.sch_tripstarttime,
        service_type: v.servicetype,
      });
    }
  }
  return out;
}

async function gzip(text) {
  const stream = new Blob([text]).stream().pipeThrough(new CompressionStream("gzip"));
  return new Response(stream).arrayBuffer();
}

export default {
  async scheduled(event, env, ctx) {
    const polledAt = new Date(event.scheduledTime).toISOString();
    const results = await Promise.allSettled(ROUTE_IDS.map(fetchRoute));

    const pings = [];
    const errors = [];
    results.forEach((r, i) => {
      if (r.status === "fulfilled") pings.push(...slimPings(ROUTE_IDS[i], r.value, polledAt));
      else errors.push(String(r.reason?.message ?? r.reason));
    });

    if (pings.length) {
      const key = `pings/${polledAt.slice(0, 10)}/${polledAt.slice(11, 13)}${polledAt.slice(14, 16)}.ndjson.gz`;
      const body = await gzip(pings.map((p) => JSON.stringify(p)).join("\n") + "\n");
      await env.PINGS.put(key, body, { httpMetadata: { contentType: "application/x-ndjson", contentEncoding: "gzip" } });
    }

    // Visible in `wrangler tail` and the dashboard's Observability tab.
    console.log(JSON.stringify({ polledAt, routes_ok: ROUTE_IDS.length - errors.length, pings: pings.length, errors }));
  },
};
