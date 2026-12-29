"""Interactive Mac key entry & ephemeral dispatch. No credentials on disk or argv."""

import argparse
import fcntl
import os
import subprocess
import sys
import time

import httpx

from trio.plan import HOSTS, MODELS, NAMES, ROOT

OUTPUT = ROOT / "output/benchmark/d5-goals"


def ask(family):
    kimi = family == "kimi"
    sites = (
        "国内站 api.moonshot.cn，国际站 api.moonshot.ai"
        if kimi
        else "DeepSeek 官方站 api.deepseek.com"
    )
    buttons = (
        '{"取消", "国际站", "国内站"} default button "国内站"'
        if kimi
        else '{"取消","验证并运行"} default button "验证并运行"'
    )
    script = f'''
    activate
    set question to "请输入 {NAMES[family]} 的官方 API Key。" & return & "{sites}。" & return & return & "本次 D5 自主探索试验共 54 局（18 题 × L1–L3），每局一次。仿真图像、题面、工具说明和本局反馈发往所选官方接口，按实际用量计费。密钥仅留在本次进程内，请勿发到聊天。"
    set reply to display dialog question with title "MaterialSense · {NAMES[family]}" default answer "" with hidden answer buttons {buttons} cancel button "取消"
    return (button returned of reply) & linefeed & (text returned of reply)
    '''
    path = OUTPUT / family / "dialog.pid"
    with subprocess.Popen(
        ["/usr/bin/osascript", "-e", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as proc:
        path.write_text(str(proc.pid))
        try:
            text, _ = proc.communicate()
        finally:
            path.unlink(missing_ok=True)
    if proc.returncode:
        print(family, "未输入或已取消", flush=True)
        return None
    site, _, key = text.partition("\n")
    site = {"国内站": "cn", "国际站": "ai", "验证并运行": "ds"}.get(site)
    key = key.strip()
    if (
        not site
        or (site == "ds") == kimi
        or len(key) < 12
        or not key.isascii()
        or not key.isprintable()
        or any(c.isspace() for c in key)
    ):
        print(family, "输入无效", flush=True)
        return None
    for i in range(3):
        try:
            r = httpx.get(
                HOSTS[site] + "/models",
                headers={"Authorization": "Bearer " + key},
                follow_redirects=False,
                timeout=25,
            )
            if r.status_code != 200:
                print(family, "列表查询失败，HTTP", r.status_code, flush=True)
                return None
            ids = [x["id"] for x in r.json()["data"]]
            if MODELS[family][0] not in ids:
                print(family, "指定模型不在列表，未调用其他型号", flush=True)
                return None
            print(family, site, MODELS[family][0], "已核实", flush=True)
            return site, key
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            if i < 2:
                time.sleep(2)
    print(family, "未能核验连接", flush=True)
    return None


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*", default=["kimi", "deepseek"])
    ap.add_argument("--staged", action="store_true")
    ap.add_argument(
        "--retain-on-error",
        action="store_true",
        help="Retain in process for an explicit retry during supervised evaluation",
    )
    ap.add_argument("--workers", type=int, default=5)
    args = ap.parse_args()
    os.umask(0o077)
    configs = {}
    locks = []
    for fam in args.names:
        assert fam in ("kimi", "deepseek")
        path = OUTPUT / fam
        path.mkdir(exist_ok=True, parents=True)
        if (path / "COMPLETE").exists():
            print(fam, "已完成，跳过", flush=True)
            continue
        lock = (path / "lock").open("a")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        locks.append(lock)
        control = path / "dispatch"
        if args.staged:
            control.unlink(missing_ok=True)
        conf = ask(fam)
        if conf:
            configs[fam] = conf
            del conf
        else:
            locks.pop().close()
    if not configs:
        return
    workers = {f: [] for f in configs}
    until = time.monotonic() + 4 * 3600
    startcounts = {f: 0 for f in configs}
    while configs and time.monotonic() < until:
        for f in list(configs):
            root = OUTPUT / f
            active = workers[f]
            for p in list(active):
                if p.poll() is not None:
                    print(f, "worker exit", p.returncode, flush=True)
                    active.remove(p)
            control = root / "dispatch"
            if not active and (
                (root / "COMPLETE").exists()
                or (
                    startcounts[f] and not control.exists() and not args.retain_on_error
                )
                or (root / "STOP").exists()
                and not args.retain_on_error
                or (root / "RELEASE").exists()
            ):
                del configs[f]
                print(f, "内存密钥已释放", flush=True)
                continue
            if args.staged and not control.exists():
                continue
            n = int(control.read_text().strip()) if args.staged else args.workers
            if args.staged:
                control.unlink()
            if not 0 < n <= 12 or n + len(active) > 12:
                continue
            for _ in range(n):
                i = startcounts[f]
                startcounts[f] += 1
                site = configs[f][0]
                env = {
                    k: os.environ[k]
                    for k in ["HOME", "PATH", "LANG", "TMPDIR"]
                    if k in os.environ
                }
                env.update(
                    OPENBLAS_NUM_THREADS="1",
                    OMP_NUM_THREADS="1",
                    VECLIB_MAXIMUM_THREADS="1",
                )
                with (root / f"worker-{int(time.time())}-{i:02d}.log").open("w") as log:
                    p = subprocess.Popen(
                        [sys.executable, "-u", "-m", "d5_goals.worker", f, site],
                        stdin=subprocess.PIPE,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        cwd=ROOT,
                        env=env,
                    )
                p.stdin.write((configs[f][1] + "\n").encode())
                p.stdin.close()
                active.append(p)
                print(f, "worker", i, p.pid, flush=True)
                time.sleep(0.14)
        time.sleep(0.8)
    for group in workers.values():
        for p in group:
            p.wait()


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        pass
    except Exception as e:  # noqa: BLE001 -- never log credential-bearing failures
        print("启动遇到问题", type(e).__name__, flush=True)
