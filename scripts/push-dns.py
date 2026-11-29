#!/usr/bin/env python3
"""Point noticeexplore.app at GitHub Pages, as code rather than dashboard clicks.

Run:  python3 scripts/push-dns.py            # show what would change
      python3 scripts/push-dns.py --apply    # make the changes

Reads CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID from .env. The token needs
Zone:Read and DNS:Edit for this zone and nothing more.

WHAT THIS DOES NOT TOUCH, and why that matters.

This script owns exactly the records listed in MANAGED below — the apex A and
AAAA records and the www CNAME. Everything else in the zone is left alone,
deliberately:

  * auth.noticeexplore.app  is created and owned by wrangler, from
    worker-auth/wrangler.toml. Deleting it breaks Google sign-in.
  * MX / SPF / DKIM records are owned by Cloudflare Email Routing. Deleting
    them silently stops support@noticeexplore.app receiving anything, and
    nothing visible fails — mail just vanishes.

So this is not a "make the zone look exactly like this file" script. A
declarative sync that deleted unknown records would take down sign-in and
email the first time it ran.

WHY proxied = False.

GitHub issues the TLS certificate for noticeexplore.app, and to do that it has
to see the domain resolving to its own servers. Turning Cloudflare's proxy on
(the orange cloud) hides that, so the certificate never issues and the site
serves an HTTPS error. The CDN is no loss for three static files.
"""

import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.cloudflare.com/client/v4"

# https://docs.github.com/pages/configuring-a-custom-domain-for-your-github-pages-site
GITHUB_PAGES_V4 = [
    "185.199.108.153",
    "185.199.109.153",
    "185.199.110.153",
    "185.199.111.153",
]
GITHUB_PAGES_V6 = [
    "2606:50c0:8000::153",
    "2606:50c0:8001::153",
    "2606:50c0:8002::153",
    "2606:50c0:8003::153",
]

ZONE_NAME = "noticeexplore.app"

MANAGED = (
    [("A", ZONE_NAME, ip) for ip in GITHUB_PAGES_V4]
    + [("AAAA", ZONE_NAME, ip) for ip in GITHUB_PAGES_V6]
    + [("CNAME", "www." + ZONE_NAME, "tris-cae.github.io")]
)


def load_env(path=".env"):
    if not os.path.exists(path):
        sys.exit("No .env found. Run this from the repository root.")
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def call(method, path, token, body=None):
    req = urllib.request.Request(
        API + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        },
    )
    try:
        return json.load(urllib.request.urlopen(req, timeout=30))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        sys.exit("Cloudflare API %s %s failed (HTTP %s):\n%s"
                 % (method, path, exc.code, detail))


def main():
    apply = "--apply" in sys.argv
    load_env()

    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    zone = os.environ.get("CLOUDFLARE_ZONE_ID")
    if not token or not zone:
        sys.exit("CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID must be set in .env")

    existing = call("GET", "/zones/%s/dns_records?per_page=200" % zone, token)
    if not existing.get("success"):
        sys.exit("Could not list records: %s" % existing.get("errors"))
    have = {(r["type"], r["name"], r["content"]) for r in existing["result"]}

    missing = [r for r in MANAGED if r not in have]

    print("Zone %s — %d records present, %d of ours missing.\n"
          % (ZONE_NAME, len(have), len(missing)))

    if not missing:
        print("Nothing to do: every managed record already exists.")
        return

    for rtype, name, content in missing:
        if not apply:
            print("  would create  %-6s %-24s %s" % (rtype, name, content))
            continue
        res = call("POST", "/zones/%s/dns_records" % zone, token, {
            "type": rtype,
            "name": name,
            "content": content,
            "ttl": 1,          # 1 means "automatic"
            "proxied": False,  # see the module docstring
        })
        ok = "created" if res.get("success") else "FAILED"
        print("  %-8s %-6s %-24s %s" % (ok, rtype, name, content))
        if not res.get("success"):
            print("    ", res.get("errors"))

    if not apply:
        print("\nNothing was changed. Re-run with --apply to create these.")


if __name__ == "__main__":
    main()
