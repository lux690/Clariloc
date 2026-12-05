"""不花钱调用接口，检查解析、日期核对和错误提示。"""

from __future__ import annotations

import json
import logging
import unittest
from unittest.mock import Mock, patch

import requests

from explainer import (
    NO_DEADLINES,
    NO_MATERIALS,
    UNKNOWN_DATE,
    ExplainerError,
    enrich_notes,
    explain_document,
    explain_with_images,
    flag_ambiguous_times,
    guard_dates,
    make_flowchart,
    normalize_flowchart,
    normalize_result,
    recognize_document,
)
from sample_notice import SAMPLE_NOTICE


def _response(content: str, status: int = 200, finish: str = "stop") -> Mock:
    response = Mock()
    response.status_code = status
    response.text = content
    response.json.return_value = {
        "choices": [
            {
                "message": {"content": content},
                "finish_reason": finish,
            }
        ]
    }
    return response


def _payload(**overrides) -> str:
    data = {
        "plain_language": "你要在2026年3月6日前把表交上去。",
        "materials": ["身份证复印件"],
        "materials_note": "",
        "deadlines": ["2026年3月6日前交表"],
        "deadline_note": "",
    }
    data.update(overrides)
    return json.dumps(data, ensure_ascii=False)


class NormalizeTests(unittest.TestCase):
    def test_fills_notes_when_lists_missing(self):
        result = normalize_result({"plain_language": "这份通知只是在打招呼。"})
        self.assertEqual(result["materials_note"], NO_MATERIALS)
        self.assertEqual(result["deadline_note"], NO_DEADLINES)
        self.assertEqual(result["materials"], [])
        self.assertEqual(result["deadlines"], [])

    def test_splits_a_single_string_list(self):
        result = normalize_result(
            {
                "plain_language": "要交两样东西。",
                "materials": "1. 身份证复印件\n2. 成绩单",
                "deadlines": "2026年3月6日前交表；公示不少于3个工作日",
            }
        )
        self.assertEqual(result["materials"], ["身份证复印件", "成绩单"])
        self.assertEqual(
            result["deadlines"],
            ["2026年3月6日前交表", "公示不少于3个工作日"],
        )

    def test_joins_plain_language_paragraph_list(self):
        result = normalize_result(
            {"plain_language": ["一年级这次不用申请。", "奖金是每年5000元。"]}
        )
        self.assertEqual(result["plain_language"], "一年级这次不用申请。\n奖金是每年5000元。")

    def test_rejects_empty_plain_language(self):
        with self.assertRaises(ExplainerError) as caught:
            normalize_result({"plain_language": "  "})
        self.assertIn("大白话", caught.exception.message)


class DateGuardTests(unittest.TestCase):
    def test_removes_invented_dates_and_keeps_source_dates(self):
        source = "请于2026年3月6日17:00前提交。发文日期是2026年2月26日。"
        result = normalize_result(
            {
                "plain_language": "请在2026年3月6日前提交。另外2026年4月1日还有复核。",
                "deadlines": ["2026年2月26日是发文日期", "2026年5月1日截止"],
            }
        )
        guarded = guard_dates(source, result)
        self.assertIn("2026年3月6日", guarded["plain_language"])
        self.assertIn(UNKNOWN_DATE, guarded["plain_language"])
        self.assertNotIn("2026年4月1日", guarded["plain_language"])
        self.assertNotIn("2026年5月1日", "".join(guarded["deadlines"]))
        self.assertIn("2026年2月26日", guarded["deadlines"][0])
        self.assertEqual(guarded["date_warnings"], ["2026年4月1日", "2026年5月1日"])

    def test_rejects_a_year_the_source_did_not_write(self):
        source = "请于3月6日前提交。"
        result = normalize_result(
            {
                "plain_language": "请在2026年3月6日前提交。",
                "deadlines": ["3月6日前交"],
            }
        )
        guarded = guard_dates(source, result)
        self.assertNotIn("2026年3月6日", guarded["plain_language"])
        self.assertIn("3月6日", guarded["deadlines"][0])
        self.assertEqual(guarded["date_warnings"], ["2026年3月6日"])

    def test_keeps_iso_date_when_chinese_date_is_in_source(self):
        source = "截止日期是2026年3月6日。"
        result = normalize_result(
            {
                "plain_language": "截止日已经写明。",
                "deadlines": ["截止：2026-03-06"],
            }
        )
        guarded = guard_dates(source, result)
        self.assertIn("2026-03-06", guarded["deadlines"][0])
        self.assertEqual(guarded["date_warnings"], [])

    def test_leaves_ambiguous_words_untouched(self):
        source = "预计开学后一个月左右公示。"
        result = normalize_result(
            {
                "plain_language": "公示时间是开学后一个月左右，不是某一天。",
                "deadlines": ["开学后一个月左右公示"],
            }
        )
        guarded = guard_dates(source, result)
        self.assertIn("开学后一个月左右", guarded["plain_language"])
        self.assertEqual(guarded["date_warnings"], [])

    def test_sample_notice_blocks_only_the_fake_date(self):
        result = normalize_result(
            {
                "plain_language": "一年级这次不用申请。奖金每年5000元。",
                "materials": ["身份证复印件一份"],
                "deadlines": [
                    "2026年3月6日17:00前交材料",
                    "2026年3月13日前学院初评",
                    "2026年3月20日12:00前送到资助科",
                    "发文日期是2026年2月26日",
                    "2026年4月8日必须再交一次",
                ],
            }
        )
        guarded = guard_dates(SAMPLE_NOTICE, result)
        joined = "\n".join(guarded["deadlines"])
        self.assertIn("2026年3月6日", joined)
        self.assertIn("2026年3月20日", joined)
        self.assertIn("2026年2月26日", joined)
        self.assertNotIn("2026年4月8日", joined)
        self.assertIn(UNKNOWN_DATE, joined)

    def test_adds_ambiguous_hint_when_model_drops_it(self):
        source = "结果于开学后一个月左右公布，具体以网站通知为准。另见2026年3月6日。"
        result = normalize_result(
            {
                "plain_language": "有一个确定的日子。",
                "deadlines": ["2026年3月6日办理"],
            }
        )
        guarded = flag_ambiguous_times(source, guard_dates(source, result))
        blob = "\n".join(guarded["deadlines"])
        self.assertIn("开学后", blob)
        self.assertIn("以网站通知为准", blob)
        self.assertIn("不要自行推算", blob)

    def test_does_not_repeat_ambiguous_phrase_already_quoted(self):
        source = "开学后一个月左右公示，具体以网站通知为准。"
        result = normalize_result(
            {
                "plain_language": "时间没写死。",
                "deadlines": ["开学后一个月左右公示，具体以网站通知为准。"],
            }
        )
        flagged = flag_ambiguous_times(source, result)
        self.assertEqual(len(flagged["deadlines"]), 1)


class RequestTests(unittest.TestCase):
    def setUp(self):
        # 重试和连接失败会写警告。测试时关掉，避免看起来像程序出错。
        logging.getLogger("explainer").setLevel(logging.CRITICAL)

    def test_retries_blank_json_once(self):
        source = "请于2026年3月6日前交表，并附身份证复印件。"
        with patch(
            "explainer.requests.post",
            side_effect=[_response("   "), _response(_payload())],
        ) as post:
            result = explain_document(source, "sk-test", "https://api.deepseek.com", "deepseek-flash")
        self.assertEqual(post.call_count, 2)
        self.assertIn("2026年3月6日", result["plain_language"])
        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["model"], "deepseek-flash")
        self.assertEqual(sent["thinking"], {"type": "disabled"})
        self.assertEqual(sent["response_format"], {"type": "json_object"})
        self.assertNotIn("sk-test", json.dumps(sent, ensure_ascii=False))

    def test_parses_json_wrapped_in_a_fence(self):
        source = "请于2026年3月6日前交表。"
        fenced = "```json\n" + _payload() + "\n```"
        with patch("explainer.requests.post", return_value=_response(fenced)):
            result = explain_document(source, "sk-test", "https://api.deepseek.com", "deepseek-flash")
        self.assertIn("身份证复印件", result["materials"])

    def test_auth_error_is_chinese_and_hides_the_key(self):
        response = _response("secret sk-super-secret", status=401)
        with patch("explainer.requests.post", return_value=response) as post:
            with self.assertRaises(ExplainerError) as caught:
                explain_document("随便写一句通知。", "sk-super-secret", "https://api.deepseek.com", "deepseek-flash")
        self.assertEqual(post.call_count, 1)
        self.assertIn("密钥", caught.exception.message)
        self.assertNotIn("sk-", caught.exception.message)

    def test_timeout_message(self):
        with patch("explainer.requests.post", side_effect=requests.Timeout("slow")):
            with self.assertRaises(ExplainerError) as caught:
                explain_document("随便写一句通知。", "sk-test", "https://api.deepseek.com", "deepseek-flash")
        self.assertIn("超时", caught.exception.message)
        self.assertNotIn("sk-test", caught.exception.message)

    def test_empty_and_too_long_do_not_call_network(self):
        with patch("explainer.requests.post") as post:
            with self.assertRaises(ExplainerError):
                explain_document("   ", "sk-test", "https://api.deepseek.com", "deepseek-flash")
            with self.assertRaises(ExplainerError):
                explain_document("文" * 8001, "sk-test", "https://api.deepseek.com", "deepseek-flash")
        post.assert_not_called()

    def test_photo_explanation_reads_transcript_and_drops_invented_dates(self):
        source_date = "请于2026年3月6日前交表，并附身份证复印件。"
        payload = {
            "transcript": source_date,
            "plain_language": "请在2026年3月6日前交表。模型还写了2026年4月1日。",
            "materials": ["身份证复印件"],
            "materials_note": "",
            "deadlines": ["2026年3月6日前交表"],
            "deadline_note": "",
        }
        images = [{"mime": "image/jpeg", "b64": "abcd"}]
        with patch("explainer.requests.post", return_value=_response(json.dumps(payload, ensure_ascii=False))) as post:
            result = explain_with_images("", images, "sk-test", "https://api.deepseek.com", "deepseek-flash")
        self.assertEqual(result["transcript"], source_date)
        self.assertIn(UNKNOWN_DATE, result["plain_language"])
        self.assertNotIn("2026年4月1日", result["plain_language"])
        sent = post.call_args.kwargs["json"]
        parts = sent["messages"][1]["content"]
        self.assertEqual(parts[1]["type"], "image_url")
        self.assertEqual(parts[1]["image_url"]["detail"], "high")
        self.assertTrue(parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        self.assertNotIn("sk-test", json.dumps(sent, ensure_ascii=False))
        self.assertEqual(sent["max_tokens"], 8000)

    def test_recognize_returns_only_the_transcript(self):
        payload = json.dumps({"transcript": "学生工作部文件\n请于2026年3月6日前交表。"}, ensure_ascii=False)
        with patch("explainer.requests.post", return_value=_response(payload)):
            text = recognize_document(
                [{"mime": "image/png", "b64": "aaaa"}],
                "sk-test",
                "https://api.deepseek.com",
                "deepseek-flash",
            )
        self.assertIn("学生工作部文件", text)
        self.assertIn("2026年3月6日", text)

    def test_enrich_uses_notes_and_blocks_invented_dates(self):
        payload = {
            "enriched": "你是二年级，可以按通知准备材料。模型写了2026年8月1日截止。",
            "applies": ["你写了自己是二年级"],
            "unknowns": ["成绩单有没有盖章，原文没写你已经办了"],
            "suggestions": ["先去学工办问表格"],
        }
        notes = "我是二年级，想申请。身份证复印件已经有了。"
        document = "请于2026年3月6日前交表。"
        with patch("explainer.requests.post", return_value=_response(json.dumps(payload, ensure_ascii=False))) as post:
            result = enrich_notes(document, notes, "sk-test", "https://api.deepseek.com", "deepseek-flash")
        self.assertIn("二年级", result["enriched"])
        self.assertIn(UNKNOWN_DATE, result["enriched"])
        self.assertNotIn("2026年8月1日", result["enriched"])
        self.assertIn("2026年3月6日", document)
        sent = post.call_args.kwargs["json"]["messages"][1]["content"]
        self.assertIn("身份证复印件已经有了", sent)
        self.assertNotIn("sk-test", sent)

    def test_enrich_without_notes_does_not_call_network(self):
        with patch("explainer.requests.post") as post:
            with self.assertRaises(ExplainerError) as caught:
                enrich_notes("一份通知", "  ", "sk-test", "https://api.deepseek.com", "deepseek-flash")
        post.assert_not_called()
        self.assertIn("我已经知道的信息", caught.exception.message)

    def test_flowchart_is_separate_and_drops_unknown_dates(self):
        payload = {
            "title": "奖学金怎么办",
            "steps": [
                {
                    "text": "先看年级",
                    "detail": "",
                    "branches": [
                        {"label": "一年级", "text": "这次不用申请"},
                        {"label": "二年级及以上", "text": "继续准备材料"},
                    ],
                },
                {"text": "2026年3月6日前交表", "detail": "模型多写了2026年9月1日", "branches": []},
            ],
        }
        with patch("explainer.requests.post", return_value=_response(json.dumps(payload, ensure_ascii=False))) as post:
            chart = make_flowchart(
                "请于2026年3月6日前交表。一年级新生不参加。",
                "",
                "sk-test",
                "https://api.deepseek.com",
                "deepseek-flash",
            )
        self.assertEqual(chart["title"], "奖学金怎么办")
        self.assertEqual(len(chart["steps"]), 2)
        self.assertEqual(chart["steps"][0]["branches"][0]["label"], "一年级")
        self.assertIn("2026年3月6日", chart["steps"][1]["text"])
        self.assertIn(UNKNOWN_DATE, chart["steps"][1]["detail"])
        self.assertNotIn("2026年9月1日", chart["steps"][1]["detail"])
        self.assertEqual(post.call_count, 1)

    def test_flowchart_without_source_does_not_call_network(self):
        with patch("explainer.requests.post") as post:
            with self.assertRaises(ExplainerError):
                make_flowchart("  ", "", "sk-test", "https://api.deepseek.com", "deepseek-flash")
        post.assert_not_called()

    def test_flowchart_rejects_empty_steps(self):
        with self.assertRaises(ExplainerError):
            normalize_flowchart({"title": "空的", "steps": [{"text": "  "}]})
