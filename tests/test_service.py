"""新的服务窗口。不访问 DeepSeek，也不改原来的页面。"""

from __future__ import annotations

import os
import unittest
from io import BytesIO
from unittest.mock import patch

import app as app_module
import service as service_module


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self._old_key = os.environ.get("DEEPSEEK_API_KEY")
        os.environ.pop("DEEPSEEK_API_KEY", None)
        self.client = service_module.app.test_client()

    def tearDown(self):
        if self._old_key is None:
            os.environ.pop("DEEPSEEK_API_KEY", None)
        else:
            os.environ["DEEPSEEK_API_KEY"] = self._old_key

    def test_new_window_is_separate_from_the_original_page(self):
        new_page = self.client.get("/").get_data(as_text=True)
        old_page = app_module.app.test_client().get("/").get_data(as_text=True)
        self.assertIn("新的服务窗口", new_page)
        self.assertIn("识别照片", new_page)
        self.assertIn("逆向丰富", new_page)
        self.assertIn("生成流程图", new_page)
        self.assertNotIn("新的服务窗口", old_page)
        self.assertNotIn("逆向丰富", old_page)
        self.assertIn("大白话说明助手", old_page)

    def test_recognize_photo_fills_the_box_without_three_sections(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-DO-NOT-LEAK"
        with patch("service.recognize_document", return_value="照片里的通知：请于2026年3月6日前交表。") as recognize:
            response = self.client.post(
                "/",
                data={
                    "action": "recognize",
                    "document": "",
                    "hints": "",
                    "photos": (BytesIO(b"\xff\xd8\xff\x00\x11"), "notice.jpg"),
                },
            )
        recognize.assert_called_once()
        self.assertEqual(recognize.call_args.args[0][0]["mime"], "image/jpeg")
        text = response.get_data(as_text=True)
        self.assertIn("照片里的通知", text)
        self.assertIn("请核对日期和金额", text)
        self.assertNotIn("大白话说明</h2>", text)
        self.assertNotIn("sk-test-DO-NOT-LEAK", text)

    def test_explain_with_photo_uses_the_image_path(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-DO-NOT-LEAK"
        fake = {
            "plain_language": "请在照片写明的日期前交表。",
            "materials": ["身份证复印件"],
            "materials_note": "",
            "deadlines": ["2026年3月6日前"],
            "deadline_note": "",
            "date_warnings": [],
            "transcript": "请于2026年3月6日前交表。",
        }
        with (
            patch("service.explain_with_images", return_value=fake) as explain,
            patch("service.explain_document") as text_only,
        ):
            response = self.client.post(
                "/",
                data={
                    "action": "explain",
                    "document": "",
                    "photos": (BytesIO(b"\x89PNG\r\n\x1a\n\x00"), "page.png"),
                },
            )
        explain.assert_called_once()
        text_only.assert_not_called()
        text = response.get_data(as_text=True)
        self.assertIn("照片里读到的文字", text)
        self.assertIn("大白话说明", text)

    def test_bad_upload_is_rejected_without_calling_model(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-DO-NOT-LEAK"
        with patch("service.recognize_document") as recognize:
            response = self.client.post(
                "/",
                data={
                    "action": "recognize",
                    "document": "",
                    "photos": (BytesIO(b"%PDF-1.4"), "form.pdf"),
                },
            )
        recognize.assert_not_called()
        self.assertIn("只能上传 JPG、PNG、WEBP 或 GIF", response.get_data(as_text=True))

    def test_enrich_and_flowchart_are_manual(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-DO-NOT-LEAK"
        enriched = {
            "enriched": "你是大一，这次通知写了新生不用申请。",
            "paragraphs": ["你是大一，这次通知写了新生不用申请。"],
            "applies": ["你写了自己是大一"],
            "unknowns": [],
            "suggestions": ["去学工办确认"],
            "date_warnings": [],
        }
        chart = {
            "title": "要不要申请",
            "steps": [{"text": "先看年级", "detail": "", "branches": []}],
            "date_warnings": [],
        }
        with patch("service.enrich_notes", return_value=enriched) as enrich, patch("service.make_flowchart") as flowchart:
            page = self.client.post(
                "/",
                data={"action": "enrich", "document": "一年级不用申请。", "hints": "我是大一"},
            )
        flowchart.assert_not_called()
        enrich.assert_called_once()
        self.assertIn("按你的信息写具体", page.get_data(as_text=True))

        with patch("service.make_flowchart", return_value=chart) as flowchart, patch("service.explain_document") as explain:
            page = self.client.post(
                "/",
                data={"action": "flowchart", "document": "一年级不用申请。", "hints": ""},
            )
        explain.assert_not_called()
        flowchart.assert_called_once()
        text = page.get_data(as_text=True)
        self.assertIn("flow-board", text)
        self.assertIn("不会每次自动出现", text)

    def test_enrich_without_notes_asks_for_them(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-DO-NOT-LEAK"
        with patch("service.enrich_notes") as enrich:
            response = self.client.post("/", data={"action": "enrich", "document": "一份通知", "hints": "  "})
        enrich.assert_not_called()
        self.assertIn("我已经知道的信息", response.get_data(as_text=True))

    def test_original_explain_still_has_no_flowchart(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-DO-NOT-LEAK"
        fake = {
            "plain_language": "看懂了。",
            "materials": [],
            "materials_note": "原文没有列出需要准备的材料",
            "deadlines": [],
            "deadline_note": "原文没有写截止日期或重要时间点",
            "date_warnings": [],
        }
        with patch("app.explain_document", return_value=fake), patch("app.make_flowchart", create=True) as chart:
            response = app_module.app.test_client().post("/", data={"action": "explain", "document": "这是一份通知。"})
        chart.assert_not_called()
        self.assertNotIn("flow-board", response.get_data(as_text=True))
