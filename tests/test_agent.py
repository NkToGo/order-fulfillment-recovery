"""Scripted actions and simulated HTTP responses. No model is required."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from evaluation.compare import assess, cases, replay, replay_all, run_local
from recovery.agent import AgentError, LocalModel, run_agent
from recovery.investigation import investigate


READS = [{"tool": name} for name in ("check_commitments", "inspect_update", "check_stock")]
REQUEST = {"tool": "request_plan", "line": 1, "sets": 4, "delivery_date": "2010-12-01"}


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.row, self.case = next(cases())

    def test_selected_tools_receive_their_own_snapshot(self):
        actions = iter([*READS, REQUEST])
        seen = []

        def choose(observations):
            seen.append(list(observations))
            return next(actions)

        run = run_agent(self.case, choose)
        self.assertEqual(seen, [[a["tool"] for a in READS[:n]] for n in range(4)])
        self.assertEqual(run.actions, [*READS, REQUEST])
        self.assertEqual(run.report, investigate(self.case))

    def test_unsupported_claim_is_checked_independently(self):
        run = run_agent(self.case, Mock(side_effect=[*READS, {**REQUEST, "sets": 40}]))
        self.assertEqual(run.report["status"], "review")
        self.assertNotIn("ship", run.report)
        scores = assess(self.row, investigate(self.case), run)
        self.assertTrue(scores["agent"]["blocked"])
        self.assertFalse(scores["agent"]["interpretation"])
        self.assertFalse(scores["agent"]["outcome"])

    def test_refer_is_a_decision_and_never_calls_the_planner(self):
        with patch("recovery.investigation.compare") as planner:
            run = run_agent(self.case, Mock(side_effect=[*READS, {"tool": "refer"}]))
            planner.assert_not_called()
        self.assertIsNone(run.error)
        self.assertNotIn("ship", run.report)
        self.assertEqual(run.report["status"], "review")

    def test_invalid_actions_stop_without_an_automatic_fallback(self):
        for actions, error in [
            ([READS[0], READS[0]], "repeated_read"),
            ([REQUEST], "missing_reads"),
            ([{"tool": "approve"}], "invalid_action"),
            ([{"tool": "inspect_update", "path": "other"}], "invalid_action"),
            ([*READS, {**REQUEST, "line": True}], "invalid_action"),
            ([*READS, {**REQUEST, "available": 40}], "invalid_action"),
            ([*READS, AgentError("connection_failed")], "connection_failed"),
        ]:
            with self.subTest(actions=actions):
                choose = Mock(side_effect=actions)
                run = run_agent(self.case, choose)
                self.assertEqual(choose.call_count, len(actions))
                self.assertEqual(run.error, error)
                self.assertNotIn("ship", run.report)

    @patch("recovery.agent.http.client.HTTPConnection")
    def test_loopback_transport_and_budget(self, connection):
        response = connection.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = json.dumps({"choices": [{
            "finish_reason": "stop", "message": {"content": json.dumps(READS[0])},
        }]}).encode()
        model = LocalModel(18080)
        for _ in range(4):
            self.assertEqual(model({}), READS[0])
        with self.assertRaisesRegex(AgentError, "request_limit"):
            model({})
        self.assertEqual(connection.call_count, 4)
        self.assertEqual(connection.call_args.args, ("127.0.0.1", 18080))
        method, path, body, _ = connection.return_value.request.call_args.args
        self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
        self.assertEqual(json.loads(body)["max_tokens"], 128)
        self.assertNotIn(b"536398", body)
        self.assertEqual(connection.return_value.close.call_count, 4)

    @patch("recovery.agent.http.client.HTTPConnection")
    def test_server_failures_never_appear_as_shipment_advice(self, connection):
        response = connection.return_value.getresponse.return_value.__enter__.return_value
        for status, data, error in (
            (302, b"", "http_error"),
            (200, b"not JSON", "invalid_response"),
            (200, b'{"choices":[],"choices":[]}', "duplicate_key"),
            (200, b'{"choices":[{"finish_reason":"length"}]}', "incomplete"),
            (200, b"x" * 65537, "response_limit"),
        ):
            with self.subTest(status=status, error=error):
                response.status = status
                response.read.return_value = data
                run = run_agent(self.case, LocalModel(18080))
                self.assertEqual(run.error, error)
                self.assertEqual(run.actions, [])
                self.assertNotIn("ship", run.report)

    def test_invalid_ports_and_large_inputs_make_no_requests(self):
        for port in (-1, 0, 65536, True):
            with self.assertRaises(ValueError):
                LocalModel(port)
        model = LocalModel(18080)
        with self.assertRaisesRegex(AgentError, "request_limit"):
            model({"text": "x" * 16384})
        self.assertEqual(model.requests, 0)


class ComparisonTests(unittest.TestCase):
    def test_credit_for_interpretation_is_independent_of_tool_support(self):
        row, case = list(cases())[-1]
        run = run_agent(case, Mock(side_effect=[*READS, REQUEST]))
        scores = assess(row, investigate(case), run)
        self.assertTrue(scores["agent"]["interpretation"])
        self.assertFalse(scores["agent"]["outcome"])
        self.assertTrue(scores["agent"]["blocked"])

    def test_blocked_bad_claim_does_not_count_as_correct_interpretation(self):
        row, case = list(cases())[4]
        run = run_agent(case, Mock(side_effect=[*READS, REQUEST]))
        scores = assess(row, investigate(case), run)
        self.assertFalse(scores["agent"]["interpretation"])
        self.assertTrue(scores["agent"]["outcome"])
        self.assertTrue(scores["agent"]["blocked"])

    def test_record_errors_and_replay_without_network(self):
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "trial"
            with patch("evaluation.compare.LocalModel") as factory:
                factory.return_value.side_effect = AgentError("connection_failed")
                factory.return_value.requests = 1
                results = run_local(18080, output)
                self.assertEqual(factory.call_count, 9)
                with self.assertRaises(FileExistsError):
                    run_local(18080, output)
            traces = output / "actions.jsonl"
            self.assertEqual(len(traces.read_text().splitlines()), 9)
            self.assertTrue(all(not r["agent"]["outcome"] for r in results))
            with patch("recovery.agent.http.client.HTTPConnection") as connection:
                self.assertEqual(replay_all(traces), results)
                connection.assert_not_called()
            traces.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                replay_all(traces)

    def test_replay_rejects_missing_or_extra_actions(self):
        _, case = next(cases())
        for actions in (READS, [*READS, REQUEST, REQUEST]):
            with self.assertRaises(ValueError):
                replay(case, {"actions": actions, "error": None})
