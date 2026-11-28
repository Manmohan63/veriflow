# VeriFlow Self-Healing Benchmark Report (`/demo-shop` — 15 DOM & API Mutations)

## Executive Comparison: Standard Brittle Playwright vs VeriFlow Self-Healing Agent

| Metric | Standard Brittle Playwright | VeriFlow Self-Healing Agent | Improvement / Telemetry |
| :--- | :---: | :---: | :--- |
| **Pass / Recovery Rate (15 Mutations)** | `0.0%` (0/15) | **`100.0%` (15/15)** | `+100.0 percentage points` |
| **Total Broken Selectors Healed** | `0` | **`75`** | Semantic text + ARIA role + layout re-grounding |
| **Mean Healing Latency (ms)** | `N/A (TimeoutError)` | **`246.28 ms`** | P95 healing latency: `735.62 ms` |
| **False-Positive Assertion Rate** | `0.0%` (0/15) | **`0.0%` (0/15)** | Verified against 15 broken-state adversarial probes |
| **Injected 500 API Errors Captured** | `0/3` (aborted on step 1) | **`3/3` (`100.0%`)** | Full HTTP 500 + `console.error` telemetry logged |

## Per-Mutation Breakdown (15 Simulated DOM & API Chaos Scenarios)

| ID | Category | Mutation Scenario | Brittle Playwright | VeriFlow Agent | Sample Healed Diff | Mean Heal Latency | False Positive? |
| :--- | :--- | :--- | :---: | :---: | :--- | :---: | :---: |
| `M01` | Renamed IDs | Randomized Hex Chaos IDs | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#mut_inp_8f3a` | `324.90 ms` | `No (0%)` |
| `M02` | Renamed IDs | BEM Convention ID Refactor + Label Swap | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#voltaudio__header_search` | `71.19 ms` | `No (0%)` |
| `M03` | Renamed IDs | Stripped IDs -> Semantic Attributes Only | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `input[aria-label="Search store catalog"]` | `41.49 ms` | `No (0%)` |
| `M04` | Moved Buttons | Mirrored Header Navigation Bar | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#mirrored-search-box` | `110.34 ms` | `No (0%)` |
| `M05` | Moved Buttons | Relocated Top-Right Card Action Bar | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#top_dock_search` | `51.86 ms` | `No (0%)` |
| `M06` | Moved Buttons | Sticky Bottom Checkout Dock | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#dock_mode_search` | `323.23 ms` | `No (0%)` |
| `M07` | Class Hierarchy | Deep Nested Wrapper Refactor (3x DOM Depth) | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#nested_v2_search` | `386.22 ms` | `No (0%)` |
| `M08` | Class Hierarchy | Button-to-Anchor ARIA Role Refactor | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#aria_link_search` | `224.94 ms` | `No (0%)` |
| `M09` | Class Hierarchy | Design System v3 Single-Column Overhaul | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#ds3_query_input` | `217.87 ms` | `No (0%)` |
| `M10` | Dynamic Modals | 150px Seasonal Promo Banner Y-Shift | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#promo_shifted_search` | `226.54 ms` | `No (0%)` |
| `M11` | Dynamic Modals | Decoy Cookie Consent Dialog Overlay | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#cookie_era_search` | `379.79 ms` | `No (0%)` |
| `M12` | Dynamic Modals | Dynamic Mini-Cart Drawer Transition | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#drawer_flow_search` | `159.09 ms` | `No (0%)` |
| `M13` | Injected 500 API | Cart Telemetry 500 Internal Server Error + Chaos IDs | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#err500_search_inp` | `217.18 ms` | `No (0%)` |
| `M14` | Injected 500 API | Recommendations 500 Degraded Fallback UI | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#degraded_fallback_search` | `178.07 ms` | `No (0%)` |
| `M15` | Injected 500 API | Inventory Sync 500 Retry + Full Chaos Overhaul | `FAIL (0%)` | **`RECOVERED`** (5 healed) | `#search-catalog-input` -> `#chaos_max_inp_99` | `781.44 ms` | `No (0%)` |

_Completed 45 live headless Chromium runs (15 Brittle + 15 VeriFlow Self-Healing + 15 Broken-State False-Positive Probes) in 202.08s._
