# Cloud test result

Commit: 96966ba6f7f11d31ddb6827641ee749f5348f2b4 (detached). Command per run, as given:
`uv run -q --python 3.12 --locked --all-packages --all-extras --directory packages/PACKAGE pytest -q -rfEs -p no:cacheprovider -n 2 -m 'browser and not live' --ui-browser BROWSER FILES`, timeout 2400 s, as user `checker` under tini.

## Runs

| package | browser | pytest summary | exit code | wall time |
|---|---|---|---|---|
| cache | chromium | 17 passed in 52.27s (0 failed, 0 skipped, 0 errors) | 0 | 54 s |
| cache | firefox | not run: Firefox missing | - | - |
| comms | chromium | 78 passed in 343.22s (0 failed, 0 skipped, 0 errors) | 0 | 344 s |
| comms | firefox | not run: Firefox missing | - | - |
| projects | chromium | 33 passed in 33.85s (0 failed, 0 skipped, 0 errors) | 0 | 34 s |
| projects | firefox | not run: Firefox missing | - | - |
| sessions | chromium | 67 passed in 211.79s (0 failed, 0 skipped, 0 errors) | 0 | 212 s |
| sessions | firefox | not run: Firefox missing | - | - |
| ui | chromium | 78 passed in 398.67s (0 failed, 0 skipped, 0 errors) | 0 | 399 s |
| ui | firefox | not run: Firefox missing | - | - |
| usage | chromium | 16 passed in 43.63s (0 failed, 0 skipped, 0 errors) | 0 | 44 s |
| usage | firefox | not run: Firefox missing | - | - |

Each Chromium run was run once, exactly as written; none was rerun, none hit its timeout. Total: 289 passed.

## Red tests

None.

## Skipped tests

None (-rs printed no skip lines in any run).

## Browsers

- Chromium: asked for revision 1248 (Chrome for Testing 156.0.8078.4; `chromium-1248` and `chromium_headless_shell-1248`). Found preinstalled in /opt/pw-browsers: `chromium-1243` and `chromium_headless_shell-1243` (plus `ffmpeg-1011`; asked `ffmpeg-1013`, not needed). Linked `/home/checker/.cache/ms-playwright/chromium-1248` -> `/opt/pw-browsers/chromium-1243` and `chromium_headless_shell-1248` -> `/opt/pw-browsers/chromium_headless_shell-1243`; every run had `PLAYWRIGHT_BROWSERS_PATH=/home/checker/.cache/ms-playwright`. So the Chromium runs used revision 1243 under the name 1248.
- Firefox: missing. Asked for revision 1555 (Firefox 157.0, `firefox-1555`). No Firefox of any revision is preinstalled (`PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers` holds only Chromium), so there was nothing to link either. One install attempt as the test user (`playwright install firefox`, with SSL_CERT_FILE and NODE_EXTRA_CA_CERTS set) failed in 3 s: the sandbox's network policy refuses both download hosts. Exact errors:
  ```
  Error: Download failed: server returned code 403 body 'request blocked: no rule or allowlist entry allows host "playwright.download.prss.microsoft.com"'. URL: https://playwright.download.prss.microsoft.com/dbazure/download/playwright/builds/firefox/1555/firefox-ubuntu-24.04.zip
  Error: Download failed: server returned code 403 body 'request blocked: no rule or allowlist entry allows host "cdn.playwright.dev"'. URL: https://cdn.playwright.dev/builds/firefox/1555/firefox-ubuntu-24.04.zip
  Failed to install browsers
  Error: Failed to download Firefox 157.0 (playwright firefox v1555), caused by
  Error: Download failure, code=1
  ```
  The 6 Firefox runs were therefore not done. To have them, the environment's network policy must allow `cdn.playwright.dev` (or `playwright.download.prss.microsoft.com`), or Firefox 1555 must be preinstalled.
- Browser step in all (dry-run, looking, linking, the Firefox attempt): about 15 s.

## The place

- nproc: 4
- free -g: Mem total 15, used 0, free 14, buff/cache 1, available 15; Swap 0
- df -h of the checkout: /dev/vda 252G size, 9.6G used, 60G avail, 14% (mounted on /)
- uname -r: 6.18.44-fc-v5796
- python: 3.12.3 (the project's venv); uv: 0.11.32

## Times (UTC, 2026-12-28)

- First command: 05:31:56
- First test run's start: 05:32:56
- Last result: 05:51:03
- Whole session up to the last result: 19 min 7 s (about 20 min with this file and the push)
- Setup: 60 s (fetch and checkout 22 s; user, certificates, apt and tini 12 s; uv's first sync with the dry-run 4 s; browsers about 15 s)
- Test runs: 18 min 7 s (1087 s, 6 Chromium runs back to back)

## Lacked or worked around

- Firefox 1555: not preinstalled and its download hosts are blocked by the network policy. Cost: 3 s, and the 6 Firefox runs.
- Chromium 1248 not preinstalled; 1243 linked in its place as told. Cost: a few seconds.
- tini not installed; apt-get installed it. Cost: 7 s.
- uv needed `native-tls = true` and the tests a non-root user with the proxy's CA bundle; done as told. Cost: under 5 s.
- The repository came already cloned (at main); only the ci/ fetch was needed.

state: left: the 6 firefox runs (Firefox 1555 cannot be downloaded here: cdn.playwright.dev and playwright.download.prss.microsoft.com are blocked with HTTP 403 by the network policy)
