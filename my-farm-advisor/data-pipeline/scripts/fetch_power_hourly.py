#!/usr/bin/env python3
"""NASA POWER HOURLY backfiller (weather acquisition leg, data-pipeline).

Fetches hourly WS10M/WS50M/T2M/RH2M/PRECTOTCORR (AG community, LOCAL time)
for every (id,lat,lon,year) point in --points CSV, writing one parquet per
point + a JSON provenance sidecar. Idempotent: existing artifacts are skipped
unless --force. One request per site-year (Mar15-Nov15 window by default;
override with --window MMDD,MMDD). POWER hindcast data is immutable — cache
is authoritative; see weather/nasa-power-weather/GUIDE.md "Hourly data".

  points.csv columns: env,lat,lon,year   (env = free-form point id)
  out: <OUT_DIR>/<env>.parquet  (+ <env>.parquet.json sidecar)

Env var MFA_DATA_ROOT (fallback: ~/.my-farm-advisor-runtime) decides the
default OUT_DIR = $MFA_DATA_ROOT/data-pipeline/shared/power_hourly/.
"""
import argparse
import concurrent.futures as cf
import json
import os
import time

import pandas as pd
import requests

API = "https://power.larc.nasa.gov/api/temporal/hourly/point"
PARAMS = "WS10M,WS50M,T2M,RH2M,PRECTOTCORR"


def fetch_one(out_dir, env, lat, lon, year, window, force):
    path = os.path.join(out_dir, f"{env}.parquet")
    if os.path.exists(path) and not force:
        return (env, "cached", 0)
    w0, w1 = window
    start, end = f"{year}{w0}", f"{year}{w1}"
    for attempt in range(3):
        try:
            r = requests.get(API, params={
                "parameters": PARAMS, "community": "AG",
                "longitude": lon, "latitude": lat,
                "start": start, "end": end, "format": "JSON",
                "timeZone": "LOCAL"}, timeout=180)
            r.raise_for_status()
            pp = r.json()["properties"]["parameter"]
            iso = sorted(pp[PARAMS.split(",")[0]])
            df = pd.DataFrame({
                "iso": iso,
                **{p: [pp[p].get(d, -999.0) for d in iso]
                   for p in PARAMS.split(",")}}).replace(-999.0, pd.NA)
            os.makedirs(out_dir, exist_ok=True)
            df.to_parquet(path, index=False)
            with open(path + ".json", "w") as fh:
                json.dump({"env": env, "lat": lat, "lon": lon,
                           "window": [start, end], "parameters": PARAMS,
                           "endpoint": API, "timeZone": "LOCAL",
                           "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                           "n_hours": len(df)}, fh, indent=1)
            return (env, "ok", len(df))
        except Exception as ex:
            if attempt == 2:
                return (env, f"FAIL {ex}", 0)
            time.sleep(3 * (attempt + 1))
    return (env, "FAIL", 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--points", required=True,
                    help="CSV with env,lat,lon,year")
    ap.add_argument("--out", default=None)
    ap.add_argument("--window", default="0315,1115")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    root = os.environ.get(
        "MFA_DATA_ROOT",
        os.environ.get("DATA_PIPELINE_DATA_ROOT",
                       os.path.expanduser("~/.my-farm-advisor-runtime")))
    out = a.out or os.path.join(root, "data-pipeline", "shared",
                                "power_hourly")
    pts = pd.read_csv(a.points, dtype={"env": str})
    win = tuple(w.strip() for w in a.window.split(","))
    t0 = time.time()
    done = fail = 0
    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = [ex.submit(fetch_one, out, r.env, float(r.lat), float(r.lon),
                          int(r.year), win, a.force)
                for r in pts.itertuples()]
        for f in cf.as_completed(futs):
            env, st, n = f.result()
            done += st in ("cached", "ok")
            fail += st.startswith("FAIL")
            if st.startswith("FAIL"):
                print(f"  {env}: {st}", flush=True)
            if (done + fail) % 25 == 0:
                print(f"  [{done+fail}/{len(pts)}] {time.time()-t0:.0f}s",
                      flush=True)
    print(f"DONE ok/cached={done} fail={fail} -> {out}"
          f" in {time.time()-t0:.0f}s")
    raise SystemExit(1 if fail else 0)


if __name__ == "__main__":
    main()
