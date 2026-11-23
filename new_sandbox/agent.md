# Rules for agents working in new_sandbox/

- DO NOT ADD ANY FILE OR FOLDER THE USER DID NOT ASK FOR. No helper scripts, no
  temporary studies, no caches, no logs, no new result folders. Temporary work
  goes in your own scratch directory outside this repo and is deleted when done.
- `new_sandbox/results/` is broker first: `results/<broker>/...`.
  FundedNext and The5ers: `results/<fundednext|the5ers>/<broker-stop|non-broker-stop>/<broker-signal|vendor-signal>/<wf|ss>/`;
  every other broker: `results/<broker>/<wf|ss>/` (e.g. `exness/wf/`).
  broker-stop = CFD_BROKER_STOPS=1 (stop/target/trail held at the broker, filled at
  the level intrabar; session/time/signal exits stay late market orders);
  broker-signal = CFD_BROKER_SIGNALS=1 (signals and fills on FundedNext's own data,
  a robustness check); vendor-signal = vendor signals, broker fills (the default
  design, matches live). The paths follow both env vars and CFD_PROTOCOL
  automatically. wf = walk-forward (`cfd_engine walkforward`), ss = simple split
  (`cfd_engine simplesplit`; FundedNext/The5ers in sample 2024-2025, out of sample
  2026). Inside each `<wf|ss>/`: `<broker>_raw/` (raw search output, override with
  CFD_SEARCH_DIR), `<package>/<broker>_raw/` for a strategy package other than
  cfd_strategies (e.g. `strategies_2/`), in wf/ the pool `<broker>/` from
  `py -m new_sandbox.fundednext_combined export` (the5ers with
  FN_NS_BROKER=the5ers), in ss/ the filtered cells `[<package>/]<broker>/` (one json
  per filter pass + FILTERED.json), and in both `[<package>/]leveraged_fundednext/`
  (filtered cells replayed on FundedNext data with the 10%-drawdown leverage +
  ladder, SUMMARY.json). Nothing else goes in results/.
- Ask before creating anything new here; if in doubt, don't.
- Book and screen caches go OUTSIDE the repo (system temp `fn_book/`; override
  with FN_NS_CACHE).
  Never create `new_sandbox/search/` or any other folder.
- Runs default to full power on the PC and the Mac at LOW priority (Idle / nice 19,
  `twohost.low_priority()`); CFD_PRIORITY=normal opts out.
