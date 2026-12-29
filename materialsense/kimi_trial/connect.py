"""Prompt on the user's Mac. Never serialize or print an API credential."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/benchmark/kimi-pilot"
HOSTS = {"国内站": "https://api.moonshot.cn/v1", "国际站": "https://api.moonshot.ai/v1"}
MODELS = ("kimi-k3.1-pro",)
PROMPT = """
set question to "粘贴 Kimi 开放平台 API Key，再按密钥来源选站点。国内站为 api.moonshot.cn，国际站为 api.moonshot.ai。" & return & return & "仅在本次运行使用。先验证 K3.1 Pro High，再将仿真图、题面和动作反馈发往所选官方 API。试跑 3 题 × 3 层，每组最多 3 次，按量计费。请勿在聊天中粘贴密钥。"
set reply to display dialog question with title "MaterialSense · Kimi 试跑" default answer "" with hidden answer buttons {"取消", "国际站", "国内站"} default button "国内站" cancel button "取消"
return (button returned of reply) & linefeed & (text returned of reply)
"""


def ask():
    r = subprocess.run(
        ["/usr/bin/osascript", "-e", PROMPT],
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode:
        print("已取消或本机对话框未能打开。没有发出模型请求。", flush=True)
        return None
    site, _, key = r.stdout.partition("\n")
    key = key.strip()
    if (
        site not in HOSTS
        or not key.isascii()
        or not key.isprintable()
        or len(key) < 12
        or any(t.isspace() for t in key)
    ):
        print("请只粘贴一条完整的 API Key。", flush=True)
        return None
    return HOSTS[site], key


def discover(url, key):
    if url not in HOSTS.values():
        raise ValueError("Unknown official endpoint")
    try:
        r = httpx.get(
            url + "/models",
            headers={"Authorization": "Bearer " + key},
            follow_redirects=False,
            timeout=20,
        )
    except httpx.HTTPError:
        return None, "官方模型列表连接失败，请检查网络。"
    if r.status_code != 200:
        return (
            None,
            f"官方接口返回 HTTP {r.status_code}。请核对开放平台站点、密钥和权限。",
        )
    try:
        names = {v["id"] for v in r.json()["data"]}
    except (KeyError, ValueError, TypeError):
        return None, "模型列表格式异常。"
    pick = next((m for m in MODELS if m in names), None)
    return pick, "" if pick else "该账号的模型列表中没有 K3.1 Pro，未调用旧型号。"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", choices=("cn", "ai"))
    args = parser.parse_args()
    os.umask(0o077)
    OUT.mkdir(parents=True, exist_ok=True)
    if (OUT / "index.html").is_file():
        print("本次试评已经完成，打开已有对照，不产生新费用。")
        subprocess.run(["open", str(OUT / "index.html")], check=False)
        return
    if args.env:
        key = os.environ.pop("MOONSHOT_API_KEY", "") or os.environ.pop(
            "KIMI_API_KEY", ""
        )
        if not key:
            print("未设置密钥。")
            return
        url = HOSTS["国内站" if args.env == "cn" else "国际站"]
    else:
        pair = ask()
        if not pair:
            return
        url, key = pair
    model, error = discover(url, key)
    if not model:
        print(error, flush=True)
        return
    print(f"已验证 {url} · {model}，等待仿真就绪。", flush=True)
    from .run import start

    start(url, model, key)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("已停止。")
    except Exception as exc:  # noqa: BLE001 -- prevent credentials appearing in a traceback
        print(
            "本轮遇到异常", type(exc).__name__, "。未打印原始请求或响应。", flush=True
        )
        sys.exit(1)
