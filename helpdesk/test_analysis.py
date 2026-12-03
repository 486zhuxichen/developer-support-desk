import json
import unittest
from http import HTTPStatus
from unittest.mock import Mock, patch

from helpdesk.analysis import AnalysisUnavailable, DeepSeekAnalyzer, validate_analysis


TICKET = {
    "title": "VS Code 终端无法启动",
    "description": "启动 PowerShell 时出现 ConPTY 错误。",
    "attempts": "切换到 CMD，问题依旧。",
}
EXPECTED_ANALYSIS = {
    "category": "terminal",
    "summary": "VS Code 集成终端启动失败。切换到 CMD 后仍有问题。",
    "missing_info": ["完整报错"],
}


def completion(content):
    response = Mock(status=HTTPStatus.OK)
    response.read.return_value = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
    return response


class DeepSeekAnalysisTests(unittest.TestCase):
    @patch("helpdesk.analysis.HTTPSConnection")
    def test_retries_blank_completion_and_validates_fields(self, connection_factory):
        connection = connection_factory.return_value
        connection.getresponse.side_effect = [
            completion("   "),
            completion(json.dumps(EXPECTED_ANALYSIS)),
        ]
        self.assertEqual(DeepSeekAnalyzer("test-key").generate(TICKET), EXPECTED_ANALYSIS)
        self.assertEqual(connection.request.call_count, 2)
        method, path = connection.request.call_args.args
        request_body = json.loads(connection.request.call_args.kwargs["body"])
        self.assertEqual((method, path), ("POST", "/chat/completions"))
        self.assertEqual(request_body["response_format"], {"type": "json_object"})
        self.assertEqual(json.loads(request_body["messages"][-1]["content"]), TICKET)
        self.assertEqual(connection.close.call_count, 2)

    @patch("helpdesk.analysis.HTTPSConnection")
    def test_invalid_schema_after_one_retry_is_an_upstream_error(self, connection_factory):
        connection = connection_factory.return_value
        connection.getresponse.return_value = completion('{"category":"invented"}')
        with self.assertRaises(AnalysisUnavailable) as error:
            DeepSeekAnalyzer("test-key").generate(TICKET)
        self.assertEqual(error.exception.status, HTTPStatus.BAD_GATEWAY)
        self.assertEqual(connection.request.call_count, 2)

    @patch("helpdesk.analysis.HTTPSConnection")
    def test_timeout_is_returned_without_resubmitting_the_request(self, connection_factory):
        connection = connection_factory.return_value
        connection.getresponse.side_effect = TimeoutError
        with self.assertRaises(AnalysisUnavailable) as error:
            DeepSeekAnalyzer("test-key").generate(TICKET)
        self.assertEqual(error.exception.status, HTTPStatus.GATEWAY_TIMEOUT)
        connection.request.assert_called_once()
        connection.close.assert_called_once()

    def test_validation_rejects_unknown_category_and_too_many_questions(self):
        for change in ({"category": ["terminal"]}, {"missing_info": ["补充报错"] * 6}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_analysis({**EXPECTED_ANALYSIS, **change})
