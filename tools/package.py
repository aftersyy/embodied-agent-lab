"""Build the two offline editions from the committed public tree, with Python 3.10+."""
import argparse
import io
import json
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://aftersyy.github.io/embodied-agent-lab/"
COMMON = {"docs/index.html", "docs/app.js", "docs/styles.css", "docs/mark.svg",
          "docs/data/metrics.js", "docs/portfolio.css", "tools/verify.py", "tools/media_check.py"}
EDITIONS = {
    "materialsense-bench": {
        "id": "rua", "key": "agents", "dir": "materialsense", "title": "机器人主动触觉探索能力评测",
        "prefix": ("materialsense/", "docs/rua/", "docs/data/workbench.js", "docs/media/tasks/",
                   "tools/studies.py", "tools/demo_clips.py", "tools/instruments.cjs", "docs/motion/", "docs/media/g03-", "docs/media/evidence."),
        "reports": ("docs/reports/materialsense.pdf", "docs/reports/logs.html"),
        "note": "交互附录自带逐步仿真回放。若要直接按步骤表路径读取输入图像和视频，可另取 step-replays.zip。"
    },
    "video-generation": {
        "id": "video", "key": "video", "dir": "video", "title": "代码生成与 WAN 3 视频生成对比",
        "prefix": ("video/", "docs/video/", "docs/media/comparisons/", "docs/media/frames/", "docs/media/warehouse.",
                   "docs/media/breakfast.", "docs/media/grip."),
        "reports": ("docs/reports/video.pdf",),
        "note": "对照视频用于观看。复算采用派生测量，真机原片、机器人模型、原始轨迹和场景工程保留在本地。"
    }
}


def standalone(path, page, edition):
    """Keep the local study intact. Mark links to the other study as online."""
    key = edition["id"]
    if path == "docs/index.html":
        link = key + "/index.html"
        return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<meta http-equiv="refresh" content="0;url={link}">'
                f'<title>{edition["title"]}</title></head><body>'
                f'<a href="{link}">进入{edition["title"]}</a></body></html>').encode()
    other = "video" if key == "rua" else "rua"
    page = page.replace(f'href="../{other}/', f'href="{SITE}{other}/')
    page = page.replace(f'href="{SITE}{other}/index.html">', f'href="{SITE}{other}/index.html">↗ ')
    page = page.replace("另一项研究 · ", "在线阅读 · ")
    page = page.replace("作品集 <span>/</span>", "离线版 <span>/</span>")
    page = page.replace('href="../index.html" rel="prev"><span>←</span> 返回作品集',
                        f'href="{SITE}" rel="prev"><span>←</span> 在线作品集')
    page = page.replace('href="../index.html"', 'href="index.html"')
    return page.encode()


def build(source, target, name, edition):
    dest = target / (name + ".zip")
    key = edition["key"]
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as out:
        def write(rel, content):
            info = zipfile.ZipInfo(name + "/" + rel, source.getinfo("docs/index.html").date_time)
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            out.writestr(info, content)

        report = edition['reports'][0]
        instructions = (f"# {edition['title']}\n\n"
                        f"完整解压后，用浏览器打开 [docs/index.html](docs/index.html)。图表和视频支持离线浏览。\n\n"
                        f"[阅读报告]({report}) · [查看方法与运行说明]({edition['dir']}/README.md) · [在线作品集]({SITE})\n\n"
                        f"{edition['note']}\n\n"
                        "在本目录执行 python3 tools/verify.py 可核对本题网页数值。需要 Python 3.10 或更高版本。\n")
        write("README.md", instructions.encode())
        for path in sorted(source.namelist()):
            if path.endswith("/"):
                continue
            if not (path in COMMON or path in edition["reports"] or path.startswith(edition["prefix"])):
                continue
            data = source.read(path)
            if path == "docs/index.html" or (path.startswith("docs/" + edition["id"] + "/") and path.endswith(".html")):
                data = standalone(path, data.decode(), edition)
            if path == "docs/data/metrics.js":
                original = json.loads(data.decode().removeprefix("window.metrics = ").removesuffix(";\n"))
                data = ("window.metrics = " + json.dumps({key: original[key]}, ensure_ascii=False, indent=2) + ";\n").encode()
            write(path, data)
    print(dest, dest.stat().st_size, "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    tree = subprocess.check_output(["git", "archive", "--format=zip", "-0", "HEAD"], cwd=ROOT)
    with zipfile.ZipFile(io.BytesIO(tree)) as source:
        for name, edition in EDITIONS.items():
            build(source, args.output, name, edition)
