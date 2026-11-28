"""Qwen profiles and local-key regressions. Credentials and upstream HTTP are fake."""

import base64
import builtins
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from dataclasses import replace
import errno
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import httpx
from fastapi import Response
from fastapi.testclient import TestClient
import launch
import main
import providers

OR_KEY = "sk-or-v1-" + "t" * 64
OTHER_KEY = "test-inherited-credential-never-used"
QWEN_38 = "qwen/qwen3.8-flash"
QWEN_35 = "qwen/qwen3.5-flash-02-23"
MODELS = (QWEN_38, QWEN_35)
API_ROOT = "https://openrouter.ai/api/v1"
REAL_CLIENT = httpx.Client
REAL_ASYNC_CLIENT = httpx.AsyncClient
PHOTO = base64.b64encode((PROJECT / "public/example-courtyard.jpg").read_bytes()).decode("ascii")
ANALYSIS = "Что видно\nНа дорожке видны лужи.\n\nЧто проверить на месте\nИзмерьте ширину и уклон прохода."
REPLY = "Сначала проверьте основание и направление стока на месте."


def completion(text):
    return {"choices": [{"finish_reason": "stop", "message": {"content": text}}]}


@contextmanager
def forbid_file_writes():
    """Allow normal imports and reads, but fail if key handling creates a file."""
    real_open, real_io_open = builtins.open, io.open

    def checked_open(original):
        def guarded(file, mode="r", *args, **kwargs):
            if any(flag in mode for flag in "wax+"):
                raise AssertionError("Key handling attempted to write a file")
            return original(file, mode, *args, **kwargs)
        return guarded

    with patch("builtins.open", side_effect=checked_open(real_open)), patch("io.open", side_effect=checked_open(real_io_open)):
        yield


class IsolatedConfigTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        providers.configure_runtime(None)
        self.addCleanup(providers.configure_runtime, None)


class ProviderConfigTests(IsolatedConfigTests):
    def test_only_two_exact_qwen_ids_are_available_and_38_is_default(self):
        self.assertEqual(set(providers.QWEN_MODELS), set(MODELS))
        self.assertEqual(providers.DEFAULT_MODEL, QWEN_38)
        configuration = providers.make_config()
        self.assertEqual(configuration.provider, "openrouter")
        self.assertEqual(configuration.label, "OpenRouter")
        self.assertEqual(configuration.photo_model, QWEN_38)
        self.assertEqual(configuration.text_model, QWEN_38)
        self.assertEqual(configuration.completion_url, API_ROOT + "/chat/completions")
        self.assertEqual(configuration.validation_url, API_ROOT + "/key")

    def test_each_profile_uses_one_model_for_photo_and_text(self):
        for model in MODELS:
            for option in ("photo_model", "text_model"):
                with self.subTest(model=model, option=option):
                    configuration = providers.make_config(key=OR_KEY, **{option: model})
                    self.assertEqual(configuration.photo_model, model)
                    self.assertEqual(configuration.text_model, model)
                    self.assertNotIn(OR_KEY, repr(configuration))

    def test_openai_custom_and_unknown_providers_are_rejected_without_echo(self):
        for provider in ("openai", "compatible", "custom", "other", "unknown-private-sentinel", None):
            with self.subTest(provider=provider), self.assertRaises(ValueError) as error:
                providers.make_config(provider, key=OR_KEY)
            self.assertNotIn(OR_KEY, str(error.exception))
            self.assertNotIn("unknown-private-sentinel", str(error.exception))

    def test_models_outside_the_exact_allowlist_are_rejected_without_echo(self):
        invalid = (
            "qwen-3.8", "qwen/qwen3.8-flash:free", "qwen/qwen3.5-flash",
            "gpt-6.1-terra", "google/gemma-4-31b-it:free", "unknown-private-sentinel",
            "sk-not-a-model", OR_KEY, "AIza-not-a-model", "gsk_not-a-model", "hf_not-a-model",
        )
        for model in invalid:
            for option in ("photo_model", "text_model"):
                with self.subTest(model=model, option=option), self.assertRaises(ValueError) as error:
                    providers.make_config(key=OR_KEY, **{option: model})
                self.assertNotIn(OR_KEY, str(error.exception))
                self.assertNotIn("private-sentinel", str(error.exception))

    def test_endpoint_overrides_are_rejected_without_echo(self):
        self.assertEqual(providers.make_config(base_url=API_ROOT).base_url, API_ROOT)
        invalid = (
            "https://gateway.example/v1", "https://api.openai.com/v1", "http://openrouter.ai/api/v1",
            "https://user:private-sentinel@openrouter.ai/api/v1",
            API_ROOT + "?key=private-sentinel", API_ROOT + "#private-sentinel",
            API_ROOT + "/" + OR_KEY, API_ROOT + "/" + OR_KEY.replace("-", "%2D"),
            "not-a-url-private-sentinel",
        )
        for address in invalid:
            with self.subTest(address=address), self.assertRaises(ValueError) as error:
                providers.make_config(key=OR_KEY, base_url=address)
            self.assertNotIn(OR_KEY, str(error.exception))
            self.assertNotIn("private-sentinel", str(error.exception))

    def test_inherited_openai_custom_and_public_overrides_are_ignored(self):
        os.environ.update(
            OPENAI_API_KEY=OTHER_KEY, ECOARCH_API_KEY=OTHER_KEY,
            ECOARCH_PROVIDER="compatible", ECOARCH_BASE_URL="https://private-sentinel.example/v1",
            ECOARCH_PHOTO_MODEL="gpt-6.1-terra", ECOARCH_TEXT_MODEL="google/gemma-4-31b-it:free",
            ECOARCH_MODEL="gpt-6-luna",
        )
        before = dict(os.environ)
        configuration = providers.get_config()
        self.assertEqual(configuration.provider, "openrouter")
        self.assertEqual(configuration.key, "")
        self.assertEqual(configuration.photo_model, QWEN_38)
        self.assertEqual(configuration.text_model, QWEN_38)
        os.environ["OPENROUTER_API_KEY"] = OR_KEY
        self.assertEqual(providers.get_config().key, OR_KEY)
        self.assertEqual({key: value for key, value in os.environ.items() if key != "OPENROUTER_API_KEY"}, before)

    def test_runtime_choice_and_empty_disable_are_memory_only(self):
        os.environ.update(OPENAI_API_KEY=OTHER_KEY, ECOARCH_API_KEY=OTHER_KEY, OPENROUTER_API_KEY=OR_KEY)
        before = dict(os.environ)
        configuration = providers.make_config(key=OR_KEY, photo_model=QWEN_35)
        with forbid_file_writes():
            providers.configure_runtime(configuration)
            self.assertEqual(providers.get_config().key, OR_KEY)
            self.assertEqual(providers.get_config().photo_model, QWEN_35)
            providers.configure_runtime(replace(configuration, key=""))
            self.assertEqual(providers.get_config().key, "")
            status = main.status(Response())
        self.assertFalse(status["enabled"])
        self.assertEqual(dict(os.environ), before)
        self.assertNotIn(OR_KEY, repr(configuration) + json.dumps(status))

    def test_runtime_revalidates_forged_provider_url_and_models(self):
        valid = providers.make_config(key=OR_KEY)
        changes = (
            {"provider": "openai"}, {"base_url": "https://private-sentinel.example/v1"},
            {"photo_model": "gpt-6.1-terra"}, {"text_model": "google/gemma-4-31b-it:free"},
        )
        for changed in changes:
            with self.subTest(changed=changed), self.assertRaises(ValueError) as error:
                providers.configure_runtime(replace(valid, **changed))
            self.assertNotIn(OR_KEY, str(error.exception))
            self.assertNotIn("private-sentinel", str(error.exception))

    def test_key_validation_uses_only_official_openrouter_endpoint_and_header(self):
        configuration = providers.make_config(key=OR_KEY)
        calls = []

        def transport(request):
            calls.append(request)
            self.assertEqual(request.method, "GET")
            self.assertEqual(str(request.url), API_ROOT + "/key")
            self.assertEqual(request.headers.get("Authorization"), "Bearer " + OR_KEY)
            self.assertNotIn(OR_KEY, str(request.url) + request.content.decode())
            return httpx.Response(200, json={"data": {}})

        with patch.object(providers.httpx, "Client", side_effect=lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(transport), **kw)):
            providers.validate_api_key(configuration)
        self.assertEqual(len(calls), 1)

    def test_bad_key_formats_and_forged_configs_never_make_an_http_request(self):
        valid = providers.make_config(key=OR_KEY)
        invalid = [replace(valid, key=key) for key in ("", OTHER_KEY, OR_KEY + "\nprivate-sentinel")]
        invalid += [replace(valid, provider="openai"), replace(valid, base_url="https://private-sentinel.example/v1")]
        with patch.object(providers.httpx, "Client") as client:
            for configuration in invalid:
                with self.subTest(configuration=repr(configuration)), self.assertRaises(ValueError) as error:
                    providers.validate_api_key(configuration)
                self.assertNotIn(OR_KEY, str(error.exception))
                self.assertNotIn("private-sentinel", str(error.exception))
        client.assert_not_called()

    def test_validation_errors_and_redirects_do_not_expose_upstream_text(self):
        for code in (302, 401, 403, 429, 500):
            calls = []

            def transport(request):
                calls.append(request)
                return httpx.Response(code, headers={"Location": "https://private-sentinel.example/steal"}, text=OR_KEY)

            with self.subTest(code=code), patch.object(
                providers.httpx, "Client", side_effect=lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(transport), **kw),
            ), self.assertRaises(ValueError) as error:
                providers.validate_api_key(providers.make_config(key=OR_KEY))
            self.assertEqual(len(calls), 1)
            self.assertNotIn(OR_KEY, str(error.exception))
            self.assertNotIn("private-sentinel", str(error.exception))

    def test_validation_rejects_management_keys_and_malformed_data(self):
        for payload in ({"data": {"is_management_key": True}}, {"data": {"is_provisioning_key": True}}, {"data": []}, {}, {"data": None}):
            with self.subTest(payload=payload), patch.object(
                providers.httpx, "Client", side_effect=lambda **kw: REAL_CLIENT(
                    transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)), **kw,
                ),
            ), self.assertRaises(ValueError):
                providers.validate_api_key(providers.make_config(key=OR_KEY))

    def test_completion_options_stay_openrouter_and_reject_unlisted_models(self):
        configuration = providers.make_config(key=OR_KEY)
        original = {"model": QWEN_38, "max_tokens": 2200, "reasoning": {"enabled": False}, "temperature": 0.2}
        adapted = providers.completion_payload(configuration, original)
        self.assertEqual(adapted, original)
        self.assertIsNot(adapted, original)
        self.assertNotIn("max_completion_tokens", adapted)
        self.assertNotIn("reasoning_effort", adapted)
        for model in ("gpt-6.1-terra", "google/gemma-4-31b-it:free", OR_KEY):
            with self.subTest(model=model), self.assertRaises(ValueError) as error:
                providers.completion_payload(configuration, {"model": model})
            self.assertNotIn(OR_KEY, str(error.exception))


class LocalLaunchTests(IsolatedConfigTests):
    def model_args(self, model=None, key_window=False):
        return SimpleNamespace(model=model, key_window=key_window)

    def test_model_menu_1_2_and_enter_choose_one_qwen_profile(self):
        for answer, model in (("1", QWEN_38), ("2", QWEN_35), ("", QWEN_38)):
            output = io.StringIO()
            with self.subTest(answer=answer), patch("builtins.input", return_value=answer), patch("getpass.getpass") as password, redirect_stdout(output):
                configuration, skip = launch.select_model(self.model_args())
            self.assertFalse(skip)
            self.assertEqual(configuration.provider, "openrouter")
            self.assertEqual((configuration.photo_model, configuration.text_model), (model, model))
            self.assertEqual(configuration.key, "")
            password.assert_not_called()
            self.assertIn("Qwen3.8", output.getvalue())
            self.assertIn("Qwen3.5", output.getvalue())

    def test_model_menu_retries_and_still_prompts_with_an_inherited_router_key(self):
        os.environ.update(OPENROUTER_API_KEY=OR_KEY, OPENAI_API_KEY=OTHER_KEY)
        with patch("builtins.input", side_effect=["9", "2"]) as choice, redirect_stdout(io.StringIO()):
            configuration, skip = launch.select_model(self.model_args())
        self.assertEqual(choice.call_count, 2)
        self.assertFalse(skip)
        self.assertEqual(configuration.photo_model, QWEN_35)
        self.assertEqual(configuration.key, OR_KEY)

    def test_model_menu_zero_disables_inherited_router_key_without_validation(self):
        os.environ["OPENROUTER_API_KEY"] = OR_KEY
        before = dict(os.environ)
        with patch("builtins.input", return_value="0"), patch.object(providers, "validate_api_key") as validation, redirect_stdout(io.StringIO()):
            configuration, skip = launch.select_model(self.model_args())
        self.assertTrue(skip)
        self.assertEqual(configuration.key, "")
        validation.assert_not_called()
        self.assertEqual(dict(os.environ), before)

    def test_explicit_alias_and_exact_model_id_bypass_menu(self):
        for selected, model in (("qwen-3.8", QWEN_38), ("qwen-3.5", QWEN_35), (QWEN_38, QWEN_38), (QWEN_35, QWEN_35)):
            with self.subTest(selected=selected), patch("builtins.input") as choice, patch("getpass.getpass") as password:
                configuration, skip = launch.select_model(self.model_args(selected))
            self.assertFalse(skip)
            self.assertEqual((configuration.photo_model, configuration.text_model), (model, model))
            choice.assert_not_called()
            password.assert_not_called()

    def test_unknown_explicit_model_is_rejected_without_echo(self):
        for selected in ("gpt-6.1-terra", "google/gemma-4-31b-it:free", "unknown-private-sentinel", OR_KEY):
            with self.subTest(selected=selected), patch("builtins.input") as choice, self.assertRaises(ValueError) as error:
                launch.select_model(self.model_args(selected))
            choice.assert_not_called()
            self.assertNotIn(OR_KEY, str(error.exception))
            self.assertNotIn("private-sentinel", str(error.exception))

    def test_hidden_terminal_retries_without_files_environment_writes_or_key_output(self):
        configuration = providers.make_config(photo_model=QWEN_35)
        output = io.StringIO()
        before = dict(os.environ)
        with patch("getpass.getpass", side_effect=["bad-test-key", OR_KEY]), patch.object(
            providers, "validate_api_key", side_effect=[ValueError("Проверьте ключ."), None],
        ) as validation, forbid_file_writes(), redirect_stdout(output):
            selected = launch.read_key(config=configuration)
        self.assertEqual(validation.call_count, 2)
        self.assertEqual(selected.key, OR_KEY)
        self.assertEqual(providers.get_config().key, OR_KEY)
        self.assertEqual(providers.get_config().photo_model, QWEN_35)
        self.assertEqual(dict(os.environ), before)
        self.assertNotIn(OR_KEY, output.getvalue())
        self.assertNotIn("bad-test-key", output.getvalue())

    def test_empty_hidden_input_disables_inherited_secret_without_authentication(self):
        os.environ["OPENROUTER_API_KEY"] = OR_KEY
        before = dict(os.environ)
        with patch("getpass.getpass", return_value=""), patch.object(providers, "validate_api_key") as validation, redirect_stdout(io.StringIO()):
            launch.read_key(config=providers.make_config())
        validation.assert_not_called()
        self.assertEqual(providers.get_config().key, "")
        self.assertEqual(dict(os.environ), before)
        self.assertFalse(main.status(Response())["enabled"])

    def test_window_retries_and_forces_hidden_input_over_inherited_key(self):
        os.environ["OPENROUTER_API_KEY"] = OR_KEY
        output = io.StringIO()
        with patch("builtins.input", return_value="2"), redirect_stdout(output):
            configuration, skip = launch.select_model(self.model_args(key_window=True))
        self.assertFalse(skip)
        self.assertEqual(configuration.key, "")
        with patch.object(launch, "window_key", side_effect=["bad-test-key", OR_KEY]) as window, patch.object(
            providers, "validate_api_key", side_effect=[ValueError("Проверьте ключ."), None],
        ), patch("getpass.getpass") as terminal, redirect_stdout(output):
            selected = launch.read_key(use_window=True, config=configuration)
        terminal.assert_not_called()
        self.assertEqual(window.call_count, 2)
        self.assertEqual(selected.key, OR_KEY)
        self.assertNotIn(OR_KEY, str(window.call_args_list) + output.getvalue())

    def test_cancelled_terminal_or_window_does_not_configure_a_key(self):
        for use_window in (False, True):
            target = "launch.window_key" if use_window else "getpass.getpass"
            with self.subTest(use_window=use_window), patch(target, side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                launch.read_key(use_window=use_window, config=providers.make_config())
            self.assertEqual(providers.get_config().key, "")

    def test_existing_terminal_clipboard_shortcut_and_key_cleanup(self):
        wrapped = '\x1b[200~"Bearer ' + OR_KEY + '"\x1b[201~'
        self.assertEqual(launch.clean_key(wrapped), OR_KEY)
        with patch.object(launch.os, "name", "nt"), patch("getpass.getpass", return_value="V"), patch.object(
            launch, "clipboard_text", return_value=wrapped,
        ) as clipboard, patch.object(providers, "validate_api_key") as validation, redirect_stdout(io.StringIO()):
            launch.read_key(config=providers.make_config())
        clipboard.assert_called_once_with()
        self.assertEqual(validation.call_args.args[0].key, OR_KEY)

    def test_window_paste_stays_masked_and_subprocess_gets_no_inherited_credentials(self):
        os.environ.update(OPENROUTER_API_KEY=OR_KEY, OPENAI_API_KEY=OTHER_KEY, ECOARCH_API_KEY=OTHER_KEY)
        before = dict(os.environ)
        result = SimpleNamespace(returncode=0, stdout=OR_KEY)
        with patch.object(launch.subprocess, "run", return_value=result) as run:
            self.assertEqual(launch.window_key("Проверьте ключ."), OR_KEY)
        command = run.call_args.args[0]
        options = run.call_args.kwargs
        self.assertTrue(options["capture_output"])
        self.assertEqual(options["creationflags"], launch.subprocess.CREATE_NO_WINDOW)
        self.assertNotIn(OR_KEY, repr(command) + repr(options))
        self.assertNotIn(OTHER_KEY, repr(command) + repr(options))
        for name in ("OPENROUTER_API_KEY", "OPENAI_API_KEY", "ECOARCH_API_KEY"):
            self.assertNotIn(name, options["env"])
        script = base64.b64decode(command[-1]).decode("utf-16le")
        self.assertIn("$keyBox.UseSystemPasswordChar = $true", script)
        self.assertIn("$keyBox.ShortcutsEnabled = $true", script)
        self.assertIn("$paste.Add_Click", script)
        self.assertIn("[System.Windows.Forms.Clipboard]::GetText()", script)
        self.assertIn("$keyBox.Text = $copied.Trim()", script)
        self.assertIn("$keyBox.Clear()", script)
        self.assertEqual(dict(os.environ), before)

    def test_window_skip_and_cancel_statuses_without_a_real_gui(self):
        with patch.object(launch.subprocess, "run", return_value=SimpleNamespace(returncode=2, stdout="")):
            self.assertEqual(launch.window_key(""), "")
        with patch.object(launch.subprocess, "run", return_value=SimpleNamespace(returncode=3, stdout="")), self.assertRaises(KeyboardInterrupt):
            launch.window_key("")

    def test_key_and_legacy_provider_flags_are_rejected_without_echoing_arguments(self):
        cases = (
            ["--api-key", OR_KEY], ["--key", OR_KEY], ["--provider", "openai"],
            ["--base-url", "https://private-sentinel.example/v1"],
            ["--photo-model", "gpt-6.1-terra"], ["--text-model", "gpt-6-luna"],
        )
        for options in cases:
            errors = io.StringIO()
            with self.subTest(options=options), patch.object(sys, "argv", ["launch.py", *options]), patch.object(
                launch.socket, "socket",
            ) as socket, redirect_stderr(errors), self.assertRaises(SystemExit) as result:
                launch.main()
            self.assertEqual(result.exception.code, 2)
            self.assertNotIn(OR_KEY, errors.getvalue())
            self.assertNotIn("private-sentinel", errors.getvalue())
            socket.assert_not_called()

    def test_duplicate_port_is_checked_before_menu_or_key_input(self):
        with patch.object(sys, "argv", ["launch.py", "--local"]), patch.object(
            launch.socket, "socket",
        ) as socket, patch.object(launch, "select_model") as select, patch("getpass.getpass") as password, patch.object(
            providers, "get_config",
        ) as configuration, redirect_stdout(io.StringIO()):
            socket.return_value.__enter__.return_value.bind.side_effect = OSError(errno.EADDRINUSE, "occupied")
            self.assertEqual(launch.main(), 1)
        select.assert_not_called()
        password.assert_not_called()
        configuration.assert_not_called()

    def test_server_stop_clears_process_key_without_environment_or_file_writes(self):
        os.environ["OPENROUTER_API_KEY"] = OR_KEY
        before = dict(os.environ)
        output = io.StringIO()
        with patch.object(sys, "argv", ["launch.py", "--model", "qwen-3.5", "--local"]), patch.object(
            launch.socket, "socket",
        ), patch.object(launch.uvicorn, "Config"), patch.object(launch.uvicorn, "Server") as server, forbid_file_writes(), redirect_stdout(output):
            server.return_value.run.side_effect = lambda **kwargs: self.assertEqual(providers.get_config().key, OR_KEY)
            self.assertEqual(launch.main(), 0)
        self.assertEqual(providers.get_config().key, "")
        self.assertEqual(providers.get_config().photo_model, QWEN_35)
        self.assertEqual(dict(os.environ), before)
        self.assertNotIn(OR_KEY, output.getvalue())

    def test_server_exception_also_clears_runtime_key(self):
        os.environ["OPENROUTER_API_KEY"] = OR_KEY
        with patch.object(sys, "argv", ["launch.py", "--model", "qwen-3.8", "--local"]), patch.object(
            launch.socket, "socket",
        ), patch.object(launch.uvicorn, "Config"), patch.object(launch.uvicorn, "Server") as server, redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
            server.return_value.run.side_effect = RuntimeError("fake server failure")
            launch.main()
        self.assertEqual(providers.get_config().key, "")


class ProviderApiTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="ecoarch-qwen-test-")
        self.addCleanup(self.folder.cleanup)
        environment = patch.dict(os.environ, {"ECOARCH_DB_PATH": str(Path(self.folder.name) / "journal.sqlite3")}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        providers.configure_runtime(providers.make_config(key=OR_KEY))
        self.addCleanup(providers.configure_runtime, None)
        self.calls = []
        self.response = lambda request, payload: httpx.Response(200, json=completion(ANALYSIS))

        def transport(request):
            payload = json.loads(request.content)
            self.assertEqual(request.headers.get("Authorization"), "Bearer " + OR_KEY)
            self.assertEqual(str(request.url), API_ROOT + "/chat/completions")
            self.assertNotIn(OR_KEY, json.dumps(payload))
            if payload["max_tokens"] == 24:
                self.assertEqual(payload["model"], providers.get_config().photo_model)
                return httpx.Response(200, json=completion("SITE_PHOTO"))
            self.calls.append((str(request.url), payload))
            return self.response(request, payload)

        factory = patch.object(main.httpx, "AsyncClient", side_effect=lambda **kw: REAL_ASYNC_CLIENT(transport=httpx.MockTransport(transport), **kw))
        factory.start()
        self.addCleanup(factory.stop)
        self.client = TestClient(main.app, base_url="http://localhost")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def analyze(self, **changes):
        payload = {"photo": PHOTO, "city": "Алматы", "details": "Сохранить дерево."}
        payload.update(changes)
        return self.client.post("/api/analyze", json=payload)

    def followup(self, **changes):
        payload = {"analysis": {"text": ANALYSIS}, "question": "Что измерить?"}
        payload.update(changes)
        return self.client.post("/api/followup", json=payload)

    def test_startup_profile_routes_photo_and_text_with_openrouter_options(self):
        for model in MODELS:
            with self.subTest(model=model):
                providers.configure_runtime(providers.make_config(key=OR_KEY, photo_model=model))
                self.calls.clear()
                response = self.analyze()
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["model"], model)
                photo = self.calls[0][1]
                self.assertEqual(photo["model"], model)
                self.assertIn("max_tokens", photo)
                self.assertEqual(photo["reasoning"], {"enabled": False})
                self.assertNotIn("max_completion_tokens", photo)
                self.assertNotIn("reasoning_effort", photo)
                self.assertEqual(photo["messages"][1]["content"][1]["type"], "image_url")
                self.response = lambda request, payload: httpx.Response(200, json=completion(REPLY))
                followup = self.followup()
                self.assertEqual(followup.status_code, 200, followup.text)
                self.assertEqual(followup.json()["model"], model)
                self.assertEqual(self.calls[1][1]["model"], model)
                self.assertTrue(all(isinstance(item["content"], str) for item in self.calls[1][1]["messages"]))
                self.assertNotIn(OR_KEY, response.text + followup.text)
                self.response = lambda request, payload: httpx.Response(200, json=completion(ANALYSIS))

    def test_browser_model_override_is_rejected_and_startup_choice_is_preserved(self):
        for model in MODELS:
            with self.subTest(model=model):
                startup = QWEN_35 if model == QWEN_38 else QWEN_38
                providers.configure_runtime(providers.make_config(key=OR_KEY, photo_model=startup))
                self.calls.clear()
                response = self.analyze(model=model)
                self.assertEqual(response.status_code, 422, response.text)
                followup = self.followup(model=model)
                self.assertEqual(followup.status_code, 422, followup.text)
                self.assertEqual(self.calls, [])
                self.assertEqual(providers.get_config().photo_model, startup)
                self.assertEqual(self.analyze().json()["model"], startup)
                self.assertEqual(self.followup().json()["model"], startup)
                self.assertEqual([call[1]["model"] for call in self.calls], [startup, startup])

    def test_repair_uses_the_startup_profile_and_records_provenance(self):
        for model in MODELS:
            with self.subTest(model=model):
                providers.configure_runtime(providers.make_config(key=OR_KEY, photo_model=model))
                self.calls.clear()
                self.response = lambda request, payload: httpx.Response(200, json=completion(
                    "На дорожке есть suficiente espacio." if len(self.calls) == 1 else ANALYSIS,
                ))
                response = self.analyze()
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["model"], model)
                self.assertEqual(response.json()["editorModel"], model)
                self.assertEqual([call[1]["model"] for call in self.calls], [model, model])
                self.assertTrue(all(isinstance(item["content"], str) for item in self.calls[1][1]["messages"]))

    def test_unknown_openai_and_gemma_request_models_are_422_before_upstream(self):
        for model in ("unknown-private-sentinel", "gpt-6.1-terra", "google/gemma-4-31b-it:free", "qwen-3.8"):
            for endpoint in (self.analyze, self.followup):
                with self.subTest(model=model, endpoint=endpoint.__name__):
                    self.calls.clear()
                    response = endpoint(model=model)
                    self.assertEqual(response.status_code, 422, response.text)
                    self.assertEqual(self.calls, [])
                    self.assertNotIn(OR_KEY, response.text)

    def test_status_is_read_only_without_browser_configuration_options(self):
        status = self.client.get("/api/status")
        self.assertEqual(status.status_code, 200)
        payload = status.json()
        self.assertTrue(payload["enabled"])
        self.assertEqual(payload, {"enabled": True, "models": {"photo": QWEN_38, "text": QWEN_38}})
        self.assertEqual(status.headers.get("cache-control"), "no-store")
        self.assertNotIn(OR_KEY, status.text)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.client.post("/api/status", json={"key": OR_KEY}).status_code, 405)
        self.assertEqual(providers.get_config().key, OR_KEY)

    def test_upstream_errors_and_redirects_do_not_leak_secrets_or_claim_free(self):
        for code in (302, 401, 402, 429, 500):
            with self.subTest(code=code):
                self.calls.clear()
                self.response = lambda request, payload, code=code: httpx.Response(
                    code, headers={"Location": "https://private-sentinel.example/private"}, json={"error": {"message": OR_KEY}},
                )
                response = self.analyze()
                self.assertGreaterEqual(response.status_code, 400)
                self.assertNotIn(OR_KEY, response.text)
                self.assertNotIn("private-sentinel", response.text)
                self.assertNotIn("Бесплатная", response.text)
                self.assertEqual(len(self.calls), 1)

    def test_echoed_key_is_rejected_before_display_or_language_repair(self):
        self.response = lambda request, payload: httpx.Response(200, json=completion(
            "На дорожке есть suficiente espacio. Переданные данные: " + OR_KEY,
        ))
        for endpoint in (self.analyze, self.followup):
            with self.subTest(endpoint=endpoint.__name__):
                self.calls.clear()
                response = endpoint()
                self.assertEqual(response.status_code, 502)
                self.assertEqual(len(self.calls), 1)
                self.assertNotIn(OR_KEY, response.text + self.client.get("/api/status").text)

    def test_empty_runtime_key_disables_api_despite_an_inherited_router_key(self):
        os.environ["OPENROUTER_API_KEY"] = OR_KEY
        providers.configure_runtime(providers.make_config(key="", photo_model=QWEN_35))
        status = self.client.get("/api/status")
        self.assertFalse(status.json()["enabled"])
        self.assertEqual(status.json()["models"]["photo"], QWEN_35)
        for endpoint in (self.analyze, self.followup):
            with self.subTest(endpoint=endpoint.__name__):
                response = endpoint()
                self.assertEqual(response.status_code, 503)
                self.assertNotIn(OR_KEY, response.text)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
