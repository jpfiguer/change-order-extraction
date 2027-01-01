"""the client against a local openai-compatible server: what it sends, and how it copes when refused."""

import json

import pytest
from conftest import reading
from fake_api import FakeAPI, error, reply

from co_extract.llm import Client, LLMError, Rejected, Settings, _json

GOOD = reading().model_dump_json()


@pytest.fixture
def api():
    servers = []

    def start(*script, **kw):
        servers.append(FakeAPI(script, **kw))
        return servers[-1]

    yield start
    for s in servers:
        s.close()


def client(server, **kw):
    return Client(Settings(api_key="test-key", base_url=server.url, timeout=5, **kw))


def test_first_request_asks_for_strict_json_and_no_reasoning(api):
    server = api(reply(GOOD))
    r = client(server).read(text="CHANGE ORDER ...")
    assert r.change_order_number.raw == "003"
    sent = server.requests[0]
    assert sent["model"] == "gpt-6-luna"
    assert sent["response_format"]["type"] == "json_schema" and sent["response_format"]["json_schema"]["strict"] is True
    assert sent["temperature"] == 0 and sent["reasoning_effort"] == "none" and sent["max_completion_tokens"] == 4000
    assert "CHANGE ORDER ..." in sent["messages"][1]["content"]


def test_strict_schema_has_every_key_required_and_closed():
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node["additionalProperties"] is False and set(node["required"]) == set(node["properties"])
            assert "default" not in node
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    from co_extract.models import reading_schema
    walk(reading_schema())


def test_rejected_parameters_are_dropped_and_remembered(api):
    server = api(
        error(400, "Unsupported value: 'reasoning_effort' does not support 'none' with this model.", param="reasoning_effort"),
        error(400, "Unsupported parameter: 'temperature' is not supported with this model.", param="temperature"),
        reply(GOOD),
    )
    c = client(server)
    c.read(text="x")
    assert "reasoning_effort" not in server.requests[2] and "temperature" not in server.requests[2]
    c.read(text="y")
    assert len(server.requests) == 4 and "temperature" not in server.requests[3]  # no second round of discovery


def test_falls_back_to_json_mode_then_plain_text(api):
    server = api(
        error(400, "response_format of type json_schema is not supported"),
        error(400, "'response_format' is not supported by this provider"),
        reply("Here you go:\n```json\n" + GOOD + "\n```"),
    )
    c = client(server)
    assert c.read(text="x").contract_number.raw == "2024-117"
    first, second, third = server.requests
    assert second["response_format"] == {"type": "json_object"}
    assert "response_format" not in third
    assert "JSON Schema" in third["messages"][0]["content"]  # the schema moves into the prompt
    assert c.describe()["output_mode"] == "text"


def test_a_501_is_a_no_not_an_outage(api):
    # seen on a local ollama runner: "501 structured output is unavailable"
    server = api(error(501, "structured output is unavailable"), error(501, "structured output is unavailable"), reply(GOOD))
    c = client(server)
    c._sdk = c._sdk.with_options(max_retries=0)
    assert c.read(text="x").contract_number.raw == "2024-117"
    assert c.describe()["output_mode"] == "text" and "response_format" not in server.requests[-1]


def test_a_real_outage_is_not_adapted_to(api):
    server = api(error(503, "overloaded, response_format json_schema queue is full"))
    c = client(server)
    c._sdk = c._sdk.with_options(max_retries=0)
    with pytest.raises(LLMError) as e:
        c.read(text="x")
    assert not isinstance(e.value, Rejected) and c.rung == 0 and len(server.requests) == 1


def test_a_parameter_named_in_the_complaint_is_dropped_before_anything_else(api):
    # "unknown ... for model ..." used to send us looking for another model id
    server = api(error(400, "Unknown parameter 'reasoning_effort' for model 'gpt-6-luna'."), reply(GOOD), models=["x/gpt-6-luna"])
    c = client(server)
    c.read(text="x")
    assert len(server.requests) == 2 and "reasoning_effort" not in server.requests[1] and c.model == "gpt-6-luna"


def test_old_token_parameter_name(api):
    server = api(error(400, "Unrecognized request argument supplied: max_completion_tokens"), reply(GOOD))
    client(server).read(text="x")
    assert server.requests[1]["max_tokens"] == 4000 and "max_completion_tokens" not in server.requests[1]


def test_gateway_model_prefix_is_resolved_once(api):
    server = api(error(404, "The model `gpt-6-luna` does not exist", code="model_not_found"), reply(GOOD),
                 models=["openai/gpt-6-luna", "openai/gpt-6.2-sol"])
    c = client(server)
    c.read(text="x")
    assert server.requests[1]["model"] == "openai/gpt-6-luna" and c.model == "openai/gpt-6-luna"


def test_unknown_model_is_an_error_not_a_guess(api):
    server = api(error(404, "The model `gpt-6-luna` does not exist"), models=["some/other-model", "a/gpt-6-luna", "b/gpt-6-luna"])
    with pytest.raises(LLMError):
        client(server).read(text="x")


def test_page_images_go_out_as_data_urls(api):
    server = api(reply(GOOD))
    client(server).read(images=[("image/png", b"\x89PNG fake"), ("image/jpeg", b"\xff\xd8 fake")])
    parts = server.requests[0]["messages"][1]["content"]
    assert [p["type"] for p in parts] == ["text", "image_url", "image_url"]
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert parts[2]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_an_endpoint_without_vision_does_not_wreck_the_ladder(api):
    server = api(reply(GOOD), error(400, "image input is not supported by this model"))
    c = client(server)
    c.read(text="x")
    with pytest.raises(Rejected):
        c.read(images=[("image/png", b"x")])
    assert c.rung == 0 and len(server.requests) == 2  # one refusal, no walking down the rungs


def test_cut_off_answer_gets_more_room_once(api):
    server = api(reply(GOOD[:50], finish="length"), reply(GOOD))
    client(server).read(text="x")
    assert server.requests[1]["max_completion_tokens"] == 16000
    server = api(reply(GOOD[:50], finish="length"))
    with pytest.raises(LLMError, match="cut off"):
        client(server).read(text="x")


def test_unusable_answers_fail_closed(api):
    with pytest.raises(LLMError, match="nothing"):
        client(api(reply(""))).read(text="x")
    with pytest.raises(LLMError, match="refused"):
        client(api(reply(None, refusal="I can't help with that"))).read(text="x")
    server = api(reply("not json at all"))
    with pytest.raises(LLMError, match="usable reading"):
        client(server).read(text="x")
    assert len(server.requests) == 2 and "could not be used" in server.requests[1]["messages"][-1]["content"]


def test_an_answer_outside_the_options_costs_no_second_call(api):
    odd = json.dumps({**json.loads(GOOD), "amount_direction": "upwards"})
    server = api(reply(odd), reply(GOOD))
    assert client(server).read(text="x").amount_direction == "unclear" and len(server.requests) == 1


def test_missing_keys_are_forgiven_and_remembered(api):
    partial = {"document_type": "change_order", "amount": {"raw": "$5.00"}, "signatures": []}
    r = client(api(reply(json.dumps(partial)))).read(text="x")
    assert r.amount.raw == "$5.00" and r.amount.quote is None
    assert r.contract_number.raw is None and r.approval.value == "unknown" and r.change_orders_in_file == 1
    assert "contract_number" in r._skipped and "amount" not in r._skipped


def test_a_reply_in_some_other_shape_is_asked_for_again(api):
    echoed = {"type": "object", "properties": {"amount": {"raw": "$5.00"}}}
    server = api(reply(json.dumps(echoed)), reply(GOOD))
    assert client(server).read(text="x").amount.raw == "$12,345.67" and len(server.requests) == 2


def test_bad_key_and_dead_endpoint_are_reported_without_the_key(api):
    with pytest.raises(LLMError) as e:
        client(api(error(401, "Incorrect API key provided: test-key"))).read(text="x")
    assert "LLM_API_KEY" in str(e.value) and "test-key" not in str(e.value)
    dead = Client(Settings(api_key="k", base_url="http://127.0.0.1:9/v1", timeout=2))
    dead._sdk = dead._sdk.with_options(max_retries=0)
    with pytest.raises(LLMError, match="LLM_BASE_URL"):
        dead.read(text="x")


def test_the_provider_message_is_cut_and_never_carries_a_key(api):
    long_key = "test-key-0123456789"
    server = api(error(403, f"Project not allowed. Key {long_key} (sk-proj-AbCdEf0123456789xyz) has no access. " + "x" * 400))
    c = Client(Settings(api_key=long_key, base_url=server.url, timeout=5))
    with pytest.raises(LLMError) as e:
        c.read(text="x")
    said = str(e.value)
    assert said.startswith("403: ") and "Key [key] ([redacted]) has no access." in said
    assert long_key not in said and "sk-proj" not in said and len(said) <= 205


def test_an_answer_that_is_not_a_chat_completion_is_an_error_not_a_crash(api):
    for body in ({"result": "ok"}, "ok", [1, 2], {"choices": [{"index": 0}]}):
        server = api(lambda request, body=body: (200, body))
        with pytest.raises(LLMError):
            client(server).read(text="x")


def test_content_that_comes_as_a_list_of_parts_is_joined(api):
    half = len(GOOD) // 2
    server = api(reply([{"type": "text", "text": GOOD[:half]}, {"type": "text", "text": GOOD[half:]}]))
    assert client(server).read(text="x").change_order_number.raw == "003"


def test_transcription_is_plain_text(api):
    server = api(reply("--- page 1 ---\nCHANGE ORDER\nOwner: [signed]"))
    out = client(server).transcribe([("image/jpeg", b"x")])
    assert out.startswith("--- page 1 ---") and "response_format" not in server.requests[0]


def test_the_question_about_signature_lines_is_short_and_plain(api):
    server = api(reply("Owner: [blank]\nContractor: [signed]"))
    assert client(server).signature_lines([("image/png", b"x")]) == "Owner: [blank]\nContractor: [signed]"
    sent = server.requests[0]
    assert "response_format" not in sent and sent["max_completion_tokens"] == 400
    assert [p["type"] for p in sent["messages"][0]["content"]] == ["text", "image_url"]


def test_answers_are_reused_from_the_cache(api, tmp_path):
    server = api(reply(GOOD))
    a = client(server, cache=tmp_path)
    a.read(text="same document")
    b = client(server, cache=tmp_path)
    b.read(text="same document")
    assert len(server.requests) == 1 and b.usage["cached"] == 1 and b.usage["calls"] == 0
    b.read(text="another document")
    assert len(server.requests) == 2


def test_a_broken_cache_file_is_ignored_and_replaced(api, tmp_path):
    server = api(reply(GOOD))
    client(server, cache=tmp_path).read(text="same document")
    (entry,) = tmp_path.glob("*.json")
    entry.write_text(entry.read_text()[:40])  # what a run killed halfway through its write leaves behind
    c = client(server, cache=tmp_path)
    assert c.read(text="same document").change_order_number.raw == "003"
    assert len(server.requests) == 2 and c.usage["cached"] == 0
    assert json.loads(entry.read_text())["finish"] == "stop" and not list(tmp_path.glob("*.tmp"))


def test_settings_from_env():
    assert Settings.from_env({}) is None
    assert Settings.from_env({"LLM_API_KEY": "  "}) is None
    s = Settings.from_env({"LLM_API_KEY": "k", "LLM_BASE_URL": "http://x/v1", "LLM_VISION": "off"})
    assert (s.base_url, s.model, s.vision, s.cache) == ("http://x/v1", "gpt-6-luna", False, None)


@pytest.mark.parametrize("text, seconds", [("45", 45.0), ("2.5", 2.5), ("30s", 60.0), ("", 60.0), ("0", 60.0), ("-5", 60.0)])
def test_a_timeout_we_cannot_read_falls_back_to_the_default(text, seconds):
    assert Settings.from_env({"LLM_API_KEY": "k", "LLM_TIMEOUT": text}).timeout == seconds


@pytest.mark.parametrize("text", ['{"a": 1}', '```json\n{"a": 1}\n```', 'Sure:\n{"a": 1}\nDone.'])
def test_json_is_dug_out_of_chatty_replies(text):
    assert _json(text) == {"a": 1}


@pytest.mark.parametrize("text", ["", "[1, 2]", "{broken", "no braces here"])
def test_json_that_is_not_an_object_is_refused(text):
    with pytest.raises(ValueError):
        _json(text)
