"""大白话说明助手的网页。

建议从 submit() 看起：
打开页面、填入试用示例、检查原文、调用 explainer、把三段结果画出来。

密钥只从环境变量读取。模板拿不到密钥，浏览器也看不到。
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, render_template, request

from explainer import MAX_CHARS, ExplainerError, explain_document
from sample_notice import SAMPLE_NOTICE

# 不管从哪个文件夹启动，都去读项目目录里的 .env。
load_dotenv(Path(__file__).resolve().parent / ".env")

MISSING_KEY = (
    "这次没有生成说明：还没有设置 API 密钥。"
    "请在项目目录的 .env 里写上 DEEPSEEK_API_KEY，"
    "保存后重新运行 python app.py。密钥不要写进代码，也不要发给别人。"
)
KEY_HINT = "还没配置 API 密钥。写好 .env 并重新启动后，才能生成说明。"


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
    # 正常通知远小于这个体积。再大就直接拒绝，避免异常请求占满内存。
    app.config["MAX_CONTENT_LENGTH"] = 256 * 1024

    @app.get("/")
    def home_page():
        return render_template("index.html", **_page_context())

    @app.post("/")
    def submit():
        action = request.form.get("action", "explain")
        document = request.form.get("document", "")

        # 试用示例只是把虚构通知填进输入框，不调用模型，也不花额度。
        if action == "sample":
            return render_template("index.html", **_page_context(document=SAMPLE_NOTICE))

        document = document.strip()
        error = _validate(document)
        result = None
        if error is None:
            try:
                result = explain_document(
                    document,
                    read_api_key(),
                    _setting("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
                    _setting("DEEPSEEK_MODEL", "deepseek-flash"),
                )
                result["plain_paragraphs"] = [
                    line.strip() for line in result["plain_language"].splitlines() if line.strip()
                ]
            except ExplainerError as exc:
                error = exc.message
            except Exception:
                # 原文可能含有家庭情况，不要把它打印到终端。
                app.logger.exception("生成说明时出错")
                error = "程序内部出错了。请看运行窗口里的报错，或稍后再试。"

        return render_template(
            "index.html",
            **_page_context(document=document, error=error, result=result),
        )

    @app.errorhandler(413)
    def too_large(_error):
        return (
            render_template(
                "index.html",
                **_page_context(error="提交的内容太长了，请只粘贴一份通知。"),
            ),
            413,
        )

    return app


def _validate(document: str) -> str | None:
    if not document:
        return "请先粘贴要说明的文件内容。可以点「试用示例」看一份通知。"
    if len(document) > MAX_CHARS:
        return (
            f"原文有 {len(document)} 个字，超过了 {MAX_CHARS} 字的上限。"
            "请只保留和你有关的部分。"
        )
    if not read_api_key():
        return MISSING_KEY
    return None


def _setting(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or default


def _page_context(document: str = "", error: str | None = None, result: dict | None = None) -> dict:
    return {
        "document": document,
        "error": error,
        "result": result,
        "max_chars": MAX_CHARS,
        "has_api_key": bool(read_api_key()),
        "missing_key_hint": KEY_HINT,
    }


app = create_app()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    raw_port = os.environ.get("PORT", "8642")
    try:
        port = int(raw_port)
    except ValueError:
        print(f"PORT={raw_port} 不是数字，已改用 8642。")
        port = 8642
    if read_api_key():
        key_state = "已读取 API 密钥"
    else:
        key_state = "尚未设置 DEEPSEEK_API_KEY，页面能打开，但还不能生成说明"
    print(f"大白话说明助手已启动：http://127.0.0.1:{port}")
    print(key_state)
    # debug 默认关闭，避免网页上露出报错细节。需要自动重载时再设置 FLASK_DEBUG=1。
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG") == "1")


if __name__ == "__main__":
    main()
