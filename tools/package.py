"""Build the two offline editions from the committed public tree, with Python 3.10+."""
import argparse
import io
import json
import re
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://aftersyy.github.io/embodied-agent-lab/"
COMMON = {"docs/index.html", "docs/app.js", "docs/styles.css", "docs/mark.svg",
          "docs/data/metrics.js", "tools/verify.py"}
EDITIONS = {
    "materialsense-bench": {
        "id": "rua", "key": "agents", "dir": "materialsense", "title": "四款模型的主动触觉探索",
        "prefix": ("materialsense/", "docs/motion/", "docs/media/g03-", "docs/media/evidence."),
        "reports": ("docs/reports/materialsense.pdf", "docs/reports/logs.html"),
        "note": "交互附录自带逐步仿真回放。若要直接按步骤表路径读取输入图像和视频，可另取 step-replays.zip。"
    },
    "video-generation": {
        "id": "video", "key": "video", "dir": "video", "title": "代码渲染与 WAN 3 视频换景对照",
        "prefix": ("video/", "docs/media/frames/", "docs/media/warehouse.",
                   "docs/media/breakfast.", "docs/media/grip."),
        "reports": ("docs/reports/video.pdf",),
        "note": "对照视频用于观看。复算采用派生测量，真机原片、机器人模型、原始轨迹和场景工程保留在本地。"
    }
}


def standalone(page, edition):
    """Preserve only this project's section and resource card for offline use."""
    other = "video" if edition["id"] == "rua" else "rua"
    page, n = re.subn(r'<section (?:class="intro"|[^>]*id="' + other +
                      r'")>.*?</section>', '', page, flags=re.S)
    assert n == 2
    page, n = re.subn(f'<article id="{other}-package">.*?</article>', '', page, flags=re.S)
    assert n == 1
    page = re.sub(r'<meta (?:property="og:|name="description")[^>]+>\n', '', page)
    page = re.sub(r'<title>.*?</title>', '<title>'+edition['title']+' · aftersyy</title>', page)
    page = re.sub(f'<a href="#{other}">.*?</a>', f'<a href="{SITE}">在线总览 ↗</a>', page)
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
            if path == "docs/index.html":
                data = standalone(data.decode(), edition)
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
