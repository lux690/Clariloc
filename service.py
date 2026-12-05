"""新的服务窗口。原来的 app.py 和它的页面不动。

建议从 submit() 看起：
打开页面、识别照片、按原文说明、按学生自己的信息逆向丰富、手动生成流程图。

密钥只从环境变量读取。模板拿不到密钥，浏览器也看不到。
照片只放在这一次请求里，不写进磁盘。
"""

from __future__ import annotations

import base64
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, render_template, request

from explainer import (
    MAX_CHARS,
    MAX_IMAGES,
    ExplainerError,
    enrich_notes,
    explain_document,
    explain_with_images,
    make_flowchart,
    recognize_document,
)
from sample_notice import SAMPLE_NOTICE

# 不管从哪个文件夹启动，都去读项目目录里的 .env。
load_dotenv(Path(__file__).resolve().parent / ".env")

MISSING_KEY = (
    "这次没有生成说明：还没有设置 API 密钥。"
    "请在项目目录的 .env 里写上 DEEPSEEK_API_KEY，"
    "保存后重新运行 python app.py。密钥不要写进代码，也不要发给别人。"
)
KEY_HINT = "还没配置 API 密钥。写好 .env 并重新启动后，才能生成说明。"
# 四张照片加上表单文字。再大就拒绝，避免一次请求占满内存。
MAX_UPLOAD_BYTES = 28 * 1024 * 1024
MAX_IMAGE_BYTES = 6 * 1024 * 1024


def read_api_key() -> str:
    """读密钥，并去掉复制时可能带上的引号或开头的 Bearer。"""
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if len(key) >= 2 and key[0] == key[-1] and key[0] in {'"', "'"}:
        key = key[1:-1].strip()
    if key.lower().startswith("bearer "):
        key = key[7:].strip()
    return key


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES

    @app.get("/")
    def home_page():
        return render_template("window.html", **_page_context())

    @app.post("/")
    def submit():
        action = request.form.get("action", "explain")
        document = request.form.get("document", "")
        hints = request.form.get("hints", "")

        # 试用示例只是把虚构通知填进输入框，不调用模型，也不花额度。
        if action == "sample":
            return render_template(
                "window.html", **_page_context(document=SAMPLE_NOTICE, hints=hints)
            )

        document = document.strip()
        hints = hints.strip()
        images: list[dict] = []
        if action in {"explain", "recognize"}:
            images, upload_error = read_uploads(request.files.getlist("photos"))
            if upload_error:
                return render_template(
                    "window.html",
                    **_page_context(document=document, hints=hints, error=upload_error),
                )

        error = _validate(action, document, hints, images)
        result = None
        enrichment = None
        flowchart = None
        notice = None
        if error is None:
            try:
                result, enrichment, flowchart, document, notice = _run_action(
                    action, document, hints, images
                )
            except ExplainerError as exc:
                error = exc.message
            except Exception:
                # 原文和照片里可能有家庭情况，不要把它打印到终端。
                app.logger.exception("生成说明时出错")
                error = "程序内部出错了。请看运行窗口里的报错，或稍后再试。"

        return render_template(
            "window.html",
            **_page_context(
                document=document,
                hints=hints,
                error=error,
                notice=notice,
                result=result,
                enrichment=enrichment,
                flowchart=flowchart,
            ),
        )

    @app.errorhandler(413)
    def too_large(_error):
        return (
            render_template(
                "window.html",
                **_page_context(error="这次提交太大了。请减少照片数量，或缩短原文。一次最多 4 张，每张不超过 6MB。"),
            ),
            413,
        )

    return app


def _run_action(
    action: str, document: str, hints: str, images: list[dict]
) -> tuple[dict | None, dict | None, dict | None, str, str | None]:
    key = read_api_key()
    base_url = _setting("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    model = _setting("DEEPSEEK_MODEL", "deepseek-flash")
    result = None
    enrichment = None
    flowchart = None
    notice = None

    if action == "recognize":
        transcript = recognize_document(images, key, base_url, model)
        document = transcript
        notice = "已把照片里的文字放进输入框。请核对日期和金额，再点「用大白话说明」。这一步还没有生成三段说明。"
    elif action == "enrich":
        enrichment = enrich_notes(document, hints, key, base_url, model)
        enrichment["paragraphs"] = _paragraphs(enrichment["enriched"])
    elif action == "flowchart":
        flowchart = make_flowchart(document, hints, key, base_url, model)
    else:
        if images:
            result = explain_with_images(document, images, key, base_url, model)
            transcript = result.get("transcript") or ""
            result["transcript_paragraphs"] = _paragraphs(transcript)
            if not document and transcript:
                document = transcript
            notice = "说明是按照片里读出的文字整理的。请核对「照片里读到的文字」，看错的地方改完可以再说明一次。"
        else:
            result = explain_document(document, key, base_url, model)
        result["plain_paragraphs"] = _paragraphs(result["plain_language"])

    return result, enrichment, flowchart, document, notice


def _validate(action: str, document: str, hints: str, images: list[dict]) -> str | None:
    if len(document) > MAX_CHARS or len(hints) > MAX_CHARS:
        return (
            f"文字超过了 {MAX_CHARS} 字的上限。"
            "请只保留和你有关的部分。"
        )
    if action == "recognize" and not images:
        return "请先选择要识别的照片。可以一次选 1 到 4 张。"
    if action == "explain" and not document and not images:
        return "请先粘贴要说明的文件内容，或上传照片。也可以点「试用示例」看一份通知。"
    if action == "enrich" and not hints:
        return "请先在「我已经知道的信息」里写几句，再点逆向丰富。例如年级、想办的事、已经有的材料。"
    if action == "flowchart" and not document and not hints:
        return "请先贴上原文、识别照片，或写下你知道的信息，再生成流程图。"
    if action in {"explain", "recognize", "enrich", "flowchart"} and not read_api_key():
        return MISSING_KEY
    return None


def read_uploads(files) -> tuple[list[dict], str | None]:
    """检查照片类型和大小。返回给模型的是类型和 base64，不保留原文件。"""
    images: list[dict] = []
    for storage in files:
        if storage is None or not getattr(storage, "filename", ""):
            continue
        data = storage.read()
        if not data:
            continue
        if len(images) >= MAX_IMAGES:
            return [], f"一次最多上传 {MAX_IMAGES} 张照片。请只保留同一份文件的页面。"
        if len(data) > MAX_IMAGE_BYTES:
            return [], "有一张照片超过 6MB。请裁剪或换一张小一点的照片。"
        mime = sniff_image(data)
        if mime is None:
            return [], "只能上传 JPG、PNG、WEBP 或 GIF 照片。Word 和 PDF 请先导出成图片，或把文字粘贴到输入框。"
        images.append({"mime": mime, "b64": base64.b64encode(data).decode("ascii")})
    return images, None


def sniff_image(data: bytes) -> str | None:
    """按文件头判断图片类型，不相信浏览器报上来的文件名。"""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _paragraphs(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _setting(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or default


def _page_context(
    document: str = "",
    hints: str = "",
    error: str | None = None,
    notice: str | None = None,
    result: dict | None = None,
    enrichment: dict | None = None,
    flowchart: dict | None = None,
) -> dict:
    return {
        "document": document,
        "hints": hints,
        "error": error,
        "notice": notice,
        "result": result,
        "enrichment": enrichment,
        "flowchart": flowchart,
        "max_chars": MAX_CHARS,
        "has_api_key": bool(read_api_key()),
        "missing_key_hint": KEY_HINT,
    }


app = create_app()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    # 不用 .env 里的 PORT。原来的页面继续占用那个端口，这个窗口固定另开一个。
    raw_port = os.environ.get("WINDOW_PORT", "8713")
    try:
        port = int(raw_port)
    except ValueError:
        print(f"WINDOW_PORT={raw_port} 不是数字，已改用 8713。")
        port = 8713
    if read_api_key():
        key_state = "已读取 API 密钥"
    else:
        key_state = "尚未设置 DEEPSEEK_API_KEY，页面能打开，但还不能生成说明"
    print(f"新的服务窗口已启动：http://127.0.0.1:{port}")
    print("原来的页面没有改，请让原来的黑色窗口继续开着。")
    print(key_state)
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG") == "1")


if __name__ == "__main__":
    main()
