# AGENTS.md

Android UI automation scripts built with Python, `uiautomator2`, `adbutils`, and `RapidOCR` (targeting OnePlus / ColorOS devices over wireless ADB or USB).

## Quick Commands

Run all commands from the repository root with the project venv (`.venv\Scripts\python.exe`):

```powershell
# Run daily scheduler (Taobao -> HelloBike, skips tasks already completed today)
.\run_daily.bat
.\.venv\Scripts\python.exe main.py --only hellobike --force --no-unlock

# Run a single app or task module directly
.\.venv\Scripts\python.exe -m apps.hellobike.main
.\.venv\Scripts\python.exe -m apps.hellobike.tasks.subtask_watch_ads
.\.venv\Scripts\python.exe test.py

# Dump current screen UI hierarchy & screenshot to debug/ui_tree_dump.xml & debug/screen.png
# Note: get_ui_tree.py uses relative paths (../debug/), so run from tools/ with PYTHONPATH=.
$env:PYTHONPATH = (Get-Location).Path; Push-Location tools; ..\.venv\Scripts\python.exe get_ui_tree.py; Pop-Location

# Convert pixel coordinates / vertical swipe delta to normalized ratios (0~1)
$env:PYTHONPATH = (Get-Location).Path; .\.venv\Scripts\python.exe tools\calc_pos.py
```

## Module Overview

- **`main.py` / `run_daily.bat`**: Top-level daily task runner. Tees stdout/stderr to `logs/YYYY-MM-DD.log` (14-day retention), tracks daily completion in `logs/daily_state.json`, connects & unlocks the device, and runs Taobao then HelloBike. Supports `--only {all,taobao,hellobike}`, `--force`, and `--no-unlock`.
- **`core/`** *(shared infrastructure — avoid modifying unless explicitly requested)*:
  - `core/device.py`: Loads `.env` (`DEVICE_IP_FILE`, `LOCK_PIN`), connects via wireless ADB with retry + USB `tcpip:5555` fallback, checks/unlocks ColorOS & AOSP lockscreen (`ensure_unlocked`), restarts apps (`restart_app`), and recovers foreground focus (`back_to_app`).
  - `core/actions.py`: Shared UI primitives `click_and_wait(d, ui_obj|key_name|pos, ...)` and `scroll_by_ratio(d, dy_ratio, ...)` with safe screen-edge clamping.
- **`apps/taobao/`** *(independent daily flow — avoid modifying when working on HelloBike)*:
  - `config.py`: Package name (`com.taobao.taobao`) and 88VIP account identifier.
  - `main.py`: Multi-account daily loop handling gold coin check-in, 88VIP 2-yuan voucher, savings-card renewal & red-packet unlock, and RapidOCR `0.01` price verification before checkout.
- **`apps/hellobike/`** *(HelloBike `com.jingyao.easybike` 奖励金 automation)*:
  - `config.py`: Package name, store fallback package (`com.heytap.market`), and common dialog/reward/page `resourceId` constants (`REWARD_DIALOG_HOST`, `REWARD_DOUBLE_BTN`, `REWARD_ACTION_BTN`, `REWARD_CLOSE_BTN`, `WELFARE_PAGE_CONTAINER`, `TREASURE_BOX_FLOAT`).
  - `utils.py`: `back_to_hello(d)` (force-stops app store redirect loop and brings HelloBike back), `leave_and_return(d, wait_sec=3.0, force_recent=True)` (handles real third-party jumps by switching to `recent` first, force-stopping the jumped app in background, waiting ≥3s or the required speedup duration in recents, then returning to HelloBike; avoids unnecessary jumps when intercepted by `com.oplus.securitypermission`), and `watch_double_ads(d, close_final=True)` (loops reward-doubling ads with safe dialog/page guards and optional final dismissal).
  - `ad_engine.py`: Pluggable rewarded-video ad engine shared by `subtask_watch_ads` and `subtask_treasure_box`. Splits ad handling into reward-state detection (`is_reward_achieved`, covering CSJ/GDT/Sigmob/ToBid `InterstitialView`/CSJ `_scrollView` scroll-feed/HelloBike `RewardProxyActivity` interstitial cards), prioritized interaction handlers (`AD_HANDLERS`: retention dialog, multi-stage CSJ/GDT background-timer speedup via `recent`, Sigmob early-jump, GDT click-to-reward, slide-browse, lottery, generic jump), multistep closing (`close_current_ad` with screen-signature change tracking + top-left/top-right/card close icons), modal continuation (`run_video_ad_session` with optional `should_pause_for_home` callback), transient ADB retry, and unknown-ad diagnostics (`save_unknown_ad_snapshot` -> `debug/unknown_ads/<timestamp>_<reason>/` + `UnknownAdError`).
  - `main.py`: Launches HelloBike, dismisses home popups, navigates to `我的 -> 奖励金`, runs top tasks + video ads + treasure box (interleaving periodic `定时领奖励` via `TimedRewardTracker`), safely scrolls to `做任务赚奖励金` (recovering if WebView accessibility tree empties on overscroll) and runs expanded tasks, then scrolls back to top to run a final timed-reward check and low-yield `limited_ad` last.
  - `tasks/`: Modular subtasks invoked from `apps/hellobike/main.py`:
    - `subtask_sign_in.py`: Daily check-in (`签到` + ad check-in).
    - `subtask_timed_reward.py`: `TimedRewardTracker` reading live `定时领奖励` countdown (`MM:SS` / `00:00` / `领奖励` / `明日来`) so long video/treasure-box sessions automatically pause to claim whenever the timer reaches zero.
    - `subtask_redpacket.py`: `限时白拿红包` rain + `继续领` loop (skips `明日来`).
    - `subtask_browse_weibo.py`: Weibo browse & scroll task (uses `仅本次允许`, closes intermediate `WebThirdHttpActivity`, clicks left title to avoid treasure-box overlap).
    - `subtask_flashback.py`: State-driven jump-and-return / direct-claim task (`定时领奖励`, `百度地图`, `同程`, `飞猪`, etc.), checking actionable sibling buttons and clicking task titles safely.
    - `subtask_watch_ads.py`: `看视频赚奖励金` entry using `ad_engine.run_video_ad_session` with `TimedRewardTracker` & `TreasureBoxTracker` interleaving.
    - `subtask_treasure_box.py`: Bottom-right floating `百宝箱` (`treasure_box_float`) video-reward loop and `TreasureBoxTracker` (reads live `MM:SS后领` cooldown, interleaves ready chests up to `max_total_videos`, cleans up popups).
    - `subtask_limited_ad.py`: `观看10秒广告领奖励金` task (runs last in `main.py`; handles modal `去浏览` -> 11s background timer via `leave_and_return` -> `watch_double_ads`).
    - `subtask_click.py`, `subsubtask_beetle_news.py`, `subsubtask_firefly_browser.py`: Interactive third-party browsing/click sub-flows.
  - Legacy / scratch scripts: `subsubtask_alipay.py` (older task prototype kept for reference).
- **`tools/`**: Debugging utilities (`get_ui_tree.py` dumps XML + screenshot to `debug/`; `calc_pos.py` converts pixel positions to ratios).
- **`test.py`**: Scratchpad for testing selectors and partial flows against a live device.
- **`debug/` & `logs/`**: Generated runtime artifacts (screenshots, UI XML dumps, daily logs, `daily_state.json`).

## Development & Debugging Conventions

- **Live UI inspection loop**: Capture current state with `tools/get_ui_tree.py` -> inspect `debug/ui_tree_dump.xml` and `debug/screen.png` -> verify selectors/steps via `test.py` -> integrate into `apps/hellobike/tasks/` and `apps/hellobike/main.py`.
- **Selectors**: Prefer `resourceId`, `text`, `textMatches`, or `description` over coordinates. When fallback coordinates are required, always use normalized ratios `(0.0~1.0)`.
- **App recovery & redirects**: HelloBike ads frequently trigger system permission prompts (`com.oplus.securitypermission`) or app-store redirects (`com.heytap.market`). Always use `back_to_hello(d)` rather than raw `d.app_start()`.
- **Environment & secrets**: Never commit `.env` or hardcode `LOCK_PIN` / device IPs. Ensure UTF-8 output (`PYTHONUTF8=1`) when running in Windows terminals.
- **Scope discipline**: Keep `core/` and `apps/taobao/` untouched during app-specific task debugging unless a shared bug is explicitly confirmed.
