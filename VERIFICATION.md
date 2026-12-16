# Verification report

Environment: Python 3.12, Node 24.24.0, npm 11.21.3, local Chromium browser. No ESP32 was connected.

| Check | Outcome |
|---|---|
| Backend unit/API suite | 22 passed |
| Independent brute-force oracle | Exact agreement on default and 20 randomized examples |
| ESLint | Passed |
| Vite production build | Passed (non-blocking >500 kB chunk-size advisory) |
| Default benchmark rendering | Passed |
| Infeasible scenario rendering | Passed |
| Reset and CSV download | Passed |
| Backend-synchronized mode change | Passed |
| Disabled physical relay without hardware | Passed |
| Display of isolated API-injected sample | Passed |
| Mobile planner and live screen (390px) | No page-width overflow |
| Browser page exceptions | None during the integration test |

Physical relay actuation, firmware compatibility, electrical safety validation and site measurements are not part of this test report.
