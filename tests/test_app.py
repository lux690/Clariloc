"""用测试用的假模型检查网页，不访问 DeepSeek。"""

from __future__ import annotations

import json
import logging
import os
import unittest
from unittest.mock import Mock, patch

import app as app_module
from explainer import ExplainerError
from sample_notice import SAMPLE_NOTICE


class AppTests(unittest.TestCase):
    def setUp(self):
        self._old_key = os.environ.get("DEEPSEEK_API_KEY")
        os.environ.pop("DEEPSEEK_API_KEY", None)
        self.client = app_module.app.test_client()

    def tearDown(self):
        if self._old_key is None:
            os.environ.pop("DEEPSEEK_API_KEY", None)
        else:
            os.environ["DEEPSEEK_API_KEY"] = self._old_key

    def test_home_page_is_chinese(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        text = response.get_data(as_text=True)
        self.assertIn("大白话说明助手", text)
        self.assertIn("本工具仅帮助理解原文，请以官方文件为准", text)
        self.assertIn("还没配置 API 密钥", text)

    def test_sample_button_fills_notice_without_calling_model(self):
        with patch("app.explain_document") as explain:
            response = self.client.post("/", data={"action": "sample", "document": ""})
        explain.assert_not_called()
        text = response.get_data(as_text=True)
        self.assertIn("国家励志奖学金", text)
        self.assertIn("一年级新生不纳入本学期评审范围", text)
        self.assertNotIn("大白话说明</h2>", text)

    def test_empty_input_returns_chinese_error(self):
        with patch("app.explain_document") as explain:
            response = self.client.post("/", data={"action": "explain", "document": "  \n  "})
        explain.assert_not_called()
        text = response.get_data(as_text=True)
        self.assertIn("请先粘贴", text)

    def test_missing_key_is_explained(self):
        response = self.client.post("/", data={"action": "explain", "document": "这是一份通知。"})
        self.assertIn("DEEPSEEK_API_KEY", response.get_data(as_text=True))

    def test_too_long_input(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-DO-NOT-LEAK"
        response = self.client.post("/", data={"action": "explain", "document": "文" * 8001})
        text = response.get_data(as_text=True)
        self.assertIn("8000", text)
        self.assertNotIn("sk-test-DO-NOT-LEAK", text)

    def test_success_renders_three_sections_and_hides_key(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-DO-NOT-LEAK"
        fake = {
            "plain_language": "一年级这次不用申请。\n奖金是每年5000元。",
            "materials": ["身份证复印件一份", "成绩单一份"],
            "materials_note": "",
            "deadlines": ["2026年3月6日17:00前交到学院学工办"],
            "deadline_note": "",
            "date_warnings": ["2026年4月8日"],
        }
        with patch("app.explain_document", return_value=fake):
            response = self.client.post("/", data={"action": "explain", "document": SAMPLE_NOTICE})
        text = response.get_data(as_text=True)
        self.assertIn("大白话说明", text)
        self.assertIn("需要准备的材料", text)
        self.assertIn("截止日期与时间点", text)
        self.assertIn("一年级这次不用申请", text)
        self.assertIn("身份证复印件一份", text)
        self.assertIn("2026年3月6日17:00前", text)
        self.assertIn("2026年4月8日", text)
        self.assertNotIn("sk-test-DO-NOT-LEAK", text)
        self.assertIn("一年级新生不纳入本学期评审范围", text)

    def test_model_error_is_shown(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-DO-NOT-LEAK"
        with patch("app.explain_document", side_effect=ExplainerError("连接 DeepSeek 超时了。请检查网络后再试一次。")):
            response = self.client.post("/", data={"action": "explain", "document": "这是一份通知。"})
        text = response.get_data(as_text=True)
        self.assertIn("超时", text)
        self.assertNotIn("sk-test-DO-NOT-LEAK", text)

    def test_unexpected_error_stays_generic(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-DO-NOT-LEAK"
        # 这个测试故意制造内部错误。先把日志调高，避免终端里打出一长串堆栈。
        app_module.app.logger.setLevel(logging.CRITICAL)
        with patch("app.explain_document", side_effect=RuntimeError("boom sk-test-DO-NOT-LEAK")):
            response = self.client.post("/", data={"action": "explain", "document": "这是一份通知。"})
        text = response.get_data(as_text=True)
        self.assertIn("程序内部出错了", text)
        self.assertNotIn("boom", text)
        self.assertNotIn("sk-", text)

    def test_quoted_key_is_accepted_but_not_shown(self):
        os.environ["DEEPSEEK_API_KEY"] = '"sk-quoted-key"'
        self.assertEqual(app_module.read_api_key(), "sk-quoted-key")
        fake = {
            "plain_language": "看懂了。",
            "materials": [],
            "materials_note": "原文没有列出需要准备的材料",
            "deadlines": [],
            "deadline_note": "原文没有写截止日期或重要时间点",
            "date_warnings": [],
        }
        with patch("app.explain_document", return_value=fake) as explain:
            response = self.client.post("/", data={"action": "explain", "document": "没有材料也没有日期。"})
        explain.assert_called_once()
        self.assertEqual(explain.call_args.args[1], "sk-quoted-key")
        text = response.get_data(as_text=True)
        self.assertIn("原文没有列出需要准备的材料", text)
        self.assertIn("原文没有写截止日期或重要时间点", text)
        self.assertNotIn("sk-quoted-key", text)

    def test_bearer_prefix_is_stripped(self):
        os.environ["DEEPSEEK_API_KEY"] = "Bearer sk-abc"
        self.assertEqual(app_module.read_api_key(), "sk-abc")

    def test_sample_notice_page_keeps_real_dates_and_drops_invented_ones(self):
        """试用示例走一遍真实的解析和日期核对，只是不访问网络。"""
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-DO-NOT-LEAK"
        payload = {
            "plain_language": "如果你是一年级，这次不用申请。\n这是国家励志奖学金，每人每年5000元。成绩要在专业前30%，而且没有不及格。",
            "materials": [
                "奖学金申请表一式两份",
                "身份证复印件一份",
                "成绩单一份",
                "家庭经济困难证明",
                "诚信承诺书一份",
            ],
            "materials_note": "",
            "deadlines": [
                "2026年3月6日17:00前把纸质材料交到学院学工办",
                "2026年3月13日前学院完成初评，公示不少于3个工作日",
                "2026年3月20日12:00前送到学生工作部资助科",
                "发文日期是2026年2月26日，这不是提交截止日期",
                "模型猜的复核日是2026年4月8日",
            ],
            "deadline_note": "",
        }
        response_mock = Mock()
        response_mock.status_code = 200
        response_mock.text = ""
        response_mock.json.return_value = {
            "choices": [
                {
                    "message": {"content": json.dumps(payload, ensure_ascii=False)},
                    "finish_reason": "stop",
                }
            ]
        }
        with patch("explainer.requests.post", return_value=response_mock):
            page = self.client.post("/", data={"action": "explain", "document": SAMPLE_NOTICE})
        text = page.get_data(as_text=True)
        self.assertIn("大白话说明", text)
        self.assertIn("需要准备的材料", text)
        self.assertIn("截止日期与时间点", text)
        self.assertIn("一年级，这次不用申请", text)
        self.assertIn("5000元", text)
        self.assertIn("身份证复印件一份", text)
        self.assertIn("2026年3月6日17:00前", text)
        self.assertIn("2026年3月20日12:00前", text)
        self.assertIn("2026年2月26日", text)
        self.assertIn("模型猜的复核日是（原文没有这个日期）", text)
        self.assertIn("请不要当成截止日期", text)
        self.assertIn("开学后", text)
        self.assertIn("以网站通知为准", text)
        self.assertNotIn("sk-test-DO-NOT-LEAK", text)
