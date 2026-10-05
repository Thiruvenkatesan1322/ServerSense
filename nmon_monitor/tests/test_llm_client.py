from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

import llm_client


class GitHubLLMRateLimitTests(SimpleTestCase):
    def _response(self, content="ok"):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )

    @patch.object(llm_client.time, "sleep")
    @patch.object(llm_client.config, "LLM_RATE_LIMIT_MAX_RETRIES", 2)
    @patch.object(llm_client.config, "LLM_PROVIDER", "github")
    def test_rate_limit_waits_and_retries_same_request(self, sleep):
        error = RuntimeError("429 Too Many Requests")
        error.status_code = 429
        error.response = SimpleNamespace(headers={"retry-after": "2"})
        completions = SimpleNamespace()
        completions.create = self._mock_calls([error, self._response("classified")])
        client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

        with patch.object(llm_client, "_get_openai_client", return_value=client):
            result = llm_client.chat([{"role": "user", "content": "question"}])

        self.assertEqual(result["message"]["content"], "classified")
        self.assertEqual(completions.create.call_count, 2)
        sleep.assert_called_once_with(2.0)

    @patch.object(llm_client.time, "sleep")
    @patch.object(llm_client.config, "LLM_RATE_LIMIT_MAX_RETRIES", 2)
    @patch.object(llm_client.config, "LLM_PROVIDER", "github")
    def test_non_rate_limit_error_is_not_retried(self, sleep):
        completions = SimpleNamespace()
        completions.create = self._mock_calls([RuntimeError("connection failed")])
        client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

        with patch.object(llm_client, "_get_openai_client", return_value=client):
            with self.assertRaisesRegex(RuntimeError, "connection failed"):
                llm_client.chat([{"role": "user", "content": "question"}])

        self.assertEqual(completions.create.call_count, 1)
        sleep.assert_not_called()

    @patch.object(llm_client.time, "sleep")
    @patch.object(llm_client.config, "LLM_RATE_LIMIT_MAX_WAIT_SECONDS", 60)
    @patch.object(llm_client.config, "LLM_RATE_LIMIT_BACKOFF_SECONDS", 5)
    @patch.object(llm_client.config, "LLM_RATE_LIMIT_MAX_RETRIES", 2)
    @patch.object(llm_client.config, "LLM_PROVIDER", "github")
    def test_rate_limit_exhaustion_raises_after_configured_waits(self, sleep):
        errors = []
        for _index in range(3):
            error = RuntimeError("429 Too Many Requests")
            error.status_code = 429
            errors.append(error)
        completions = SimpleNamespace()
        completions.create = self._mock_calls(errors)
        client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

        with patch.object(llm_client, "_get_openai_client", return_value=client):
            with self.assertRaisesRegex(RuntimeError, "429 Too Many Requests"):
                llm_client.chat([{"role": "user", "content": "question"}])

        self.assertEqual(completions.create.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [5, 10])

    @patch.object(llm_client.config, "GROQ_MODEL", "llama-test")
    @patch.object(llm_client.config, "LLM_PROVIDER", "groq")
    def test_groq_uses_configured_openai_compatible_client(self):
        completions = SimpleNamespace()
        completions.create = self._mock_calls([self._response("groq answer")])
        client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

        with patch.object(llm_client, "_get_groq_client", return_value=client):
            result = llm_client.chat(
                [{"role": "user", "content": "question"}],
                options={"temperature": 0.0, "num_predict": 50},
            )

        self.assertEqual(result["message"]["content"], "groq answer")
        completions.create.assert_called_once_with(
            model="llama-test",
            messages=[{"role": "user", "content": "question"}],
            temperature=0.0,
            max_tokens=50,
        )

    @patch.object(llm_client.time, "sleep")
    @patch.object(llm_client.config, "GROQ_MODEL", "retired-model")
    @patch.object(llm_client.config, "LLM_PROVIDER", "groq")
    def test_groq_model_not_found_is_clear_and_not_retried(self, sleep):
        error = RuntimeError(
            "The model `retired-model` does not exist or you do not have access to it."
        )
        error.status_code = 404
        error.body = {"code": "model_not_found"}
        completions = SimpleNamespace()
        completions.create = self._mock_calls([error])
        client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

        with patch.object(llm_client, "_get_groq_client", return_value=client):
            with self.assertRaisesRegex(
                llm_client.LLMModelUnavailableError,
                "Configured groq model 'retired-model' is unavailable",
            ):
                llm_client.chat([{"role": "user", "content": "question"}])

        self.assertEqual(completions.create.call_count, 1)
        sleep.assert_not_called()

    @patch.object(llm_client.config, "LLM_PROVIDER", "invalid")
    def test_unknown_provider_does_not_fall_through_to_ollama(self):
        with self.assertRaisesRegex(ValueError, "Unsupported LLM_PROVIDER"):
            llm_client.chat([{"role": "user", "content": "question"}])

    @staticmethod
    def _mock_calls(results):
        from unittest.mock import Mock

        calls = []
        for result in results:
            calls.append(result if isinstance(result, Exception) else result)
        return Mock(side_effect=calls)