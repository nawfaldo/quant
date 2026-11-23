"""PC + Mac on one job list, no unit run twice.

A run is a list of UNITS (any string id, the same list on both hosts). Before
working a unit a host CLAIMS it with an atomic `mkdir` in the claim directory on
the Mac (`~/quant/.twohost/<run>/claims/<unit>`): the Mac does it locally, the
PC over ssh. Whoever gets the directory runs the unit; the other skips it, so a
fast host simply takes more units. A finished unit writes its result pickle on
its own host (`.twohost/<run>/results/<unit>.pkl`) and touches `<unit>/done`
in the claim directory.

The LEAD host (the PC) then `collect()`s: it pulls the Mac's result pickles over
ssh until every unit has one, and merges them. Re-running the same run id skips
units already done (a crashed claim without `done` must be cleared by hand:
`rm -r ~/quant/.twohost/<run>/claims/<unit>` on the Mac).

    from new_sandbox import twohost
    if twohost.enabled():
        if twohost.claim(unit):
            ... work ...
            twohost.finish(unit, result)
    rows = twohost.collect(all_units)      # lead only

Launch both hosts with `new_sandbox/twohost_run.sh` (see its header).
"""
from __future__ import annotations

import hashlib
import io
import os
import pickle
import subprocess
import sys
import tarfile
import time

RUN = os.environ.get("TWOHOST_RUN", "")
MAC = os.environ.get("TWOHOST_MAC", "mac")              # ssh alias of the Mac
MAC_ROOT = os.environ.get("TWOHOST_MAC_ROOT", "quant")  # repo dir on the Mac, from ~
IS_MAC = sys.platform == "darwin"
#: TWOHOST_LOCAL=1 (2026-11-08, the Mac went off the network mid-run): the
#: claim board lives on THIS host, so a lone PC can finish a run alone.
LOCAL = os.environ.get("TWOHOST_LOCAL") == "1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def low_priority():
    """Run at the lowest CPU priority (user, 2026-11-10: "full power, low
    priority" is the default run). Windows: IDLE_PRIORITY_CLASS; macOS/Linux:
    nice 19. Children and pool workers inherit it. CFD_PRIORITY=normal skips."""
    if os.environ.get("CFD_PRIORITY", "low") != "low":
        return
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            k = ctypes.windll.kernel32
            k.GetCurrentProcess.restype = wintypes.HANDLE
            k.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            k.SetPriorityClass(k.GetCurrentProcess(), 0x40)
        else:
            os.nice(19 - os.nice(0))
    except Exception:                         # noqa: BLE001
        pass


def enabled():
    return bool(RUN)


def unit_id(*parts):
    """A short filesystem-safe id for a unit made of any values."""
    return hashlib.md5("|".join(map(str, parts)).encode()).hexdigest()[:16]


def _local(*parts):
    return os.path.join(ROOT, ".twohost", RUN, *parts)


def _remote(*parts):
    return "/".join([MAC_ROOT, ".twohost", RUN, *parts])


def _ssh(cmd, timeout=120):
    # 2026-11-07: a claim ssh hung 10+ min from a hidden (no-console) worker and
    # froze the replay -- no stdin, and a hard timeout that callers retry.
    try:
        return subprocess.run(["ssh", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15",
                               "-o", "ServerAliveCountMax=2", MAC, cmd],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(["ssh"], 255, "", f"ssh timed out after {timeout}s")


def claim(unit):
    """True if this host now owns `unit` (and it is not done yet)."""
    if IS_MAC or LOCAL:
        claims = _local("claims")
        os.makedirs(claims, exist_ok=True)
        try:
            os.mkdir(os.path.join(claims, unit))
            return True
        except FileExistsError:
            return False
    # 2026-11-10: a ~1 minute LAN drop killed three PC instances at the old
    # five quick retries; keep trying for about half an hour instead.
    # 2026-11-18: the mkdir can succeed with its reply lost; the retry then saw
    # "File exists" and the unit was never run. The claim now carries a token
    # written in the same command, and "exists with my token" means mine.
    import uuid
    token = uuid.uuid4().hex
    path = _remote("claims", unit)
    for attempt in range(60):
        r = _ssh(f"mkdir -p {_remote('claims')} && mkdir {path} && echo {token} > {path}/owner")
        if r.returncode == 0:
            return True
        if "File exists" in r.stderr:
            if attempt == 0:
                return False                    # never ours: no earlier try of this call
            mine = _ssh(f"cat {path}/owner 2>/dev/null")
            if mine.returncode == 255:          # cannot tell yet: ask again
                time.sleep(min(30, 2 * (attempt + 1)))
                continue
            return mine.stdout.strip() == token
        time.sleep(min(30, 2 * (attempt + 1)))  # ssh hiccup: retry, never run unclaimed
    raise RuntimeError(f"twohost: cannot reach {MAC} to claim {unit}: {r.stderr.strip()}")


def fetch(rel_dir, local_dir, units, budget=8000):
    """Copy files from `~/<MAC_ROOT>/<rel_dir>` on the Mac into `local_dir`.
    `units` is a list of file-name lists; a unit is written only when every one
    of its files came back (in list order, each atomically). The names go out
    in chunks of at most `budget` characters (Windows caps a command line at
    32 KB; one long line failed silently, 2026-11-18). A file the Mac does not
    have yet is simply skipped; an ssh or archive failure is printed.
    Returns the number of units written."""
    import tarfile
    if not units:
        return 0
    chunks, cur, size_ = [], [], 0
    for unit in units:
        need = sum(len(n) + 1 for n in unit)
        if cur and size_ + need > budget:
            chunks.append(cur)
            cur, size_ = [], 0
        cur.append(unit)
        size_ += need
    if cur:
        chunks.append(cur)
    os.makedirs(local_dir, exist_ok=True)
    wrote = 0
    for chunk in chunks:
        names = " ".join(n for unit in chunk for n in unit)
        try:
            r = subprocess.run(["ssh", "-o", "ConnectTimeout=15", MAC,
                                f"cd ~/{MAC_ROOT}/{rel_dir} && tar cf - {names} 2>/dev/null; true"],
                               capture_output=True, stdin=subprocess.DEVNULL, timeout=900)
        except (subprocess.TimeoutExpired, OSError) as error:
            print(f"twohost fetch: ssh to {MAC} failed: {error!r}", flush=True)
            continue
        if r.returncode != 0:
            print(f"twohost fetch: ssh to {MAC} exited {r.returncode}: "
                  f"{r.stderr.decode(errors='replace').strip()[-300:]}", flush=True)
            continue
        if not r.stdout.strip(b"\0"):
            continue                              # none of these exist on the Mac yet
        try:
            with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
                got = {os.path.basename(m.name): m for m in tar.getmembers() if m.isfile()}
                for unit in chunk:
                    if not all(n in got for n in unit):
                        continue
                    for n in unit:
                        target = os.path.join(local_dir, n)
                        with open(target + ".part", "wb") as handle:
                            handle.write(tar.extractfile(got[n]).read())
                        os.replace(target + ".part", target)
                    wrote += 1
        except (tarfile.TarError, OSError) as error:
            print(f"twohost fetch: bad archive from {MAC} ({len(r.stdout)} bytes): {error!r}", flush=True)
    return wrote


def push(paths):
    """Copy files (absolute or repo-relative) to the same repo paths on the Mac,
    plus the research code -- for a lead that starts its Mac side itself
    (`start_mac`) instead of through `twohost_run.sh`."""
    import glob
    rel = {os.path.relpath(os.path.abspath(p), ROOT) for p in paths}
    rel |= {os.path.relpath(p, ROOT) for p in
            glob.glob(os.path.join(ROOT, "sandbox", "research", "*.py"))
            + glob.glob(os.path.join(ROOT, "sandbox", "research", "fill_models", "*.py"))
            + glob.glob(os.path.join(ROOT, "new_sandbox", "**", "*.py"), recursive=True)
            if "__pycache__" not in p}
    rel.add(os.path.join("sandbox", "__init__.py"))
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name in sorted(rel):
            tar.add(os.path.join(ROOT, name), arcname=name.replace(os.sep, "/"))
    r = subprocess.run(["ssh", "-o", "ConnectTimeout=15", MAC,
                        f"cd ~/{MAC_ROOT} && tar xf -"], input=buffer.getvalue(),
                       capture_output=True)
    if r.returncode:
        raise RuntimeError(f"twohost: push to {MAC} failed: {r.stderr.decode().strip()}")


#: The Mac's worker count when the lead starts it (`start_mac`): every core.
MAC_WORKERS = int(os.environ.get("TWOHOST_MAC_WORKERS", "8"))


def start_mac(module, args, log):
    """Start `python -m module args --workers MAC_WORKERS` on the Mac in the
    background, in this run, logging to `.twohost/<run>/<log>` there."""
    import shlex
    env = " ".join(f"{k}={shlex.quote(v)}" for k, v in os.environ.items()
                   if k.startswith(("CFD_", "EXNESS_", "FN_", "TWOHOST_", "T5_")) and k != "FN_OUT_DIR")
    cmd = (f"cd ~/{MAC_ROOT} && mkdir -p .twohost/{RUN} && (env {env} PYTHONIOENCODING=utf-8 "
           f"nohup caffeinate -is .venv/bin/python -m {module} {' '.join(map(shlex.quote, args))} "
           f"--workers {MAC_WORKERS} > .twohost/{RUN}/{log} 2>&1) > /dev/null 2>&1 < /dev/null &")
    r = _ssh(cmd)
    if r.returncode:
        raise RuntimeError(f"twohost: cannot start the Mac side: {r.stderr.strip()}")
    print(f"twohost {RUN}: Mac started ({MAC_WORKERS} workers) -> .twohost/{RUN}/{log}",
          flush=True)


def release(unit):
    """Give a claimed unit back (it failed): another host or instance may run it.
    2026-11-10: failures were marked done, and an instance whose children could
    not start (0xC0000142) "finished" 131 units in minutes without running any."""
    import shutil
    if IS_MAC or LOCAL:
        shutil.rmtree(_local("claims", unit), ignore_errors=True)
    else:
        _ssh(f"rm -rf {_remote('claims', unit)}")


def finish(unit, result):
    """Store `unit`'s result on this host and mark it done on the claim board."""
    os.makedirs(_local("results"), exist_ok=True)
    tmp = _local("results", unit + ".tmp")
    with open(tmp, "wb") as handle:
        pickle.dump(result, handle, protocol=5)
    os.replace(tmp, _local("results", unit + ".pkl"))
    if IS_MAC or LOCAL:
        open(os.path.join(_local("claims", unit), "done"), "w").close()
    else:
        _ssh(f"touch {_remote('claims', unit, 'done')}")


def collect(units, poll=20):
    """Lead host: every unit's result, pulling the Mac's until all exist."""
    units = list(units)
    os.makedirs(_local("results"), exist_ok=True)
    while True:
        have = {u for u in units if os.path.exists(_local("results", u + ".pkl"))}
        missing = [u for u in units if u not in have]
        if not missing:
            break
        if not IS_MAC:
            r = subprocess.run(["ssh", "-o", "ConnectTimeout=15", MAC,
                                f"cd {_remote('results')} 2>/dev/null && tar cf - --exclude='*.tmp' ."],
                               capture_output=True)
            if r.returncode == 0 and r.stdout:
                with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
                    for member in tar.getmembers():
                        name = os.path.basename(member.name)
                        if member.isfile() and name.endswith(".pkl") \
                                and not os.path.exists(_local("results", name)):
                            data = tar.extractfile(member).read()
                            with open(_local("results", name), "wb") as handle:
                                handle.write(data)
            if len([u for u in units if os.path.exists(_local("results", u + ".pkl"))]) == len(units):
                continue
        print(f"twohost: waiting for {len(missing)} of {len(units)} units", flush=True)
        time.sleep(poll)
    out = {}
    for u in units:
        with open(_local("results", u + ".pkl"), "rb") as handle:
            out[u] = pickle.load(handle)
    return out
