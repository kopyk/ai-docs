"""The xAI API cookbook's code runs as written.

Extracts the ```python blocks from docs/ai/xai-cookbook.md and runs them as
printed: the first block is first_request.py, the rest build ask_docs.py. The
sample Markdown file and the command-line question come from the page too.

No request reaches the xAI API. The tests use the real `openai` package, so its
request building, response parsing, retries and exception classes are the ones a
reader gets, but its HTTP transport is a stub. The stub's success response has
the shape in xAI's Responses API reference. That documentation doesn't describe
an error body, so the error text here is a placeholder.
"""

import json
import re
import sys

import httpx2
import openai
import pytest

from conftest import ROOT, fenced_blocks, read_doc, table_under_heading

DOC_PATH = "ai/xai-cookbook.md"
RESPONSES_URL = "https://api.grok.com/v1/responses"
ERROR_TEXT = "placeholder error text"


def response_body(text):
    """A completed response in the documented shape: a reasoning item, then a message."""
    return {
        "id": "resp_stub",
        "object": "response",
        "created_at": 1798502400,
        "model": "grok-4.7",
        "status": "completed",
        "store": False,
        "error": None,
        "incomplete_details": None,
        "parallel_tool_calls": True,
        "previous_response_id": None,
        "tool_choice": "auto",
        "tools": [],
        "output": [
            {
                "id": "rs_stub",
                "type": "reasoning",
                "status": "completed",
                "summary": [{"type": "summary_text", "text": "not part of the answer"}],
            },
            {
                "id": "msg_stub",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            },
        ],
        "usage": {
            "input_tokens": 100,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": 20,
            "output_tokens_details": {"reasoning_tokens": 10},
            "total_tokens": 120,
        },
    }


class StubApi:
    """Stands in for the network: records each request and returns a set reply."""

    def __init__(self):
        self.requests = []
        self.answer = "Backups are kept for 30 days [1]."
        self.status = 200
        self.offline = False

    def __call__(self, request):
        self.requests.append(request)
        if self.offline:
            raise httpx2.ConnectError("stub: no network", request=request)
        if self.status != 200:
            headers = {"retry-after-ms": "1"}  # keeps the SDK's retries fast
            return httpx2.Response(self.status, json={"error": ERROR_TEXT}, headers=headers)
        return httpx2.Response(200, json=response_body(self.answer))

    def sent(self):
        return json.loads(self.requests[-1].content)


@pytest.fixture
def api(monkeypatch):
    stub = StubApi()
    real_client = openai.OpenAI

    def client_with_stub_transport(**kwargs):
        return real_client(**kwargs, http_client=httpx2.Client(transport=httpx2.MockTransport(stub)))

    monkeypatch.setattr(openai, "OpenAI", client_with_stub_transport)
    monkeypatch.setenv("XAI_API_KEY", "test-key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    return stub


def python_blocks():
    blocks = fenced_blocks(read_doc(DOC_PATH), "python")
    assert len(blocks) == 5, "expected five Python blocks: first request, retrieve, ask, check, entry point"
    return blocks


def run(source, filename, name="__main__"):
    namespace = {"__name__": name}
    exec(compile(source, filename, "exec"), namespace)  # noqa: S102 - the point is to run the page
    return namespace


def command_question():
    """The question in the page's `python ask_docs.py docs "..."` command."""
    match = re.search(r'^python ask_docs\.py docs "([^"]+)"$', read_doc(DOC_PATH), re.M)
    assert match, "the page shows the command to run"
    return match.group(1)


@pytest.fixture
def script():
    """ask_docs.py as a module: every block after the first, in order."""
    return run("\n".join(python_blocks()[1:]), "ask_docs.py", name="ask_docs")


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A folder holding docs/backup-tool.md with the text printed in Step 3."""
    (sample,) = fenced_blocks(read_doc(DOC_PATH), "markdown")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "backup-tool.md").write_text(sample, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run_command(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["ask_docs.py", *args])
    run("\n".join(python_blocks()[1:]), "ask_docs.py")


def test_first_request_runs_as_printed(api, capsys):
    api.answer = "A changelog lists what changed in each release."
    run(python_blocks()[0], "first_request.py")
    assert capsys.readouterr().out.strip() == api.answer, "only the message text is printed, not the reasoning"
    (request,) = api.requests
    assert request.method == "POST" and str(request.url) == RESPONSES_URL
    assert request.headers["authorization"] == "Bearer test-key"
    assert api.sent() == {"model": "grok-4.7", "input": "In one sentence, what is a changelog?"}


def test_printed_command_answers_from_the_sample_file(api, project, monkeypatch, capsys):
    run_command(monkeypatch, "docs", command_question())
    out = capsys.readouterr().out
    (expected_line,) = fenced_blocks(read_doc(DOC_PATH), "text")
    assert out == f"{api.answer}\n\nPassages cited:\n{expected_line}"
    assert len(api.requests) == 1


def test_request_carries_the_prompt_numbered_passages_and_question(api, project, script):
    question = command_question()
    found = script["find_passages"](script["load_passages"]("docs"), question)
    script["ask"](question, found)
    sent = api.sent()
    assert str(api.requests[0].url) == RESPONSES_URL
    assert sent["model"] == "grok-4.7"
    assert sent["store"] is False
    system, user = sent["input"]
    assert system == {"role": "system", "content": script["SYSTEM_PROMPT"]}
    assert user["role"] == "user" and user["content"].endswith(f"Question: {question}")
    for number, (source, text) in enumerate(found, start=1):
        assert f"[{number}] {source}\n{text}" in user["content"]


def test_retrieval_ranks_the_answer_first_and_respects_k(project, script):
    passages = script["load_passages"]("docs")
    assert len(passages) == 4, "one passage per heading in the sample file"
    find = script["find_passages"]
    source, text = find(passages, command_question())[0]
    assert text.startswith("## Retention") and "30 days" in text
    assert len(find(passages, "backup backups project", k=2)) == 2
    assert find(passages, "How long are snapshots stored?") == [], "the Limits section says this question finds nothing"


def test_list_sources_flags_missing_and_invented_citations(script):
    found = [("docs/a.md", "# A\ntext"), ("docs/b.md", "# B\ntext")]
    list_sources = script["list_sources"]
    assert list_sources("One [2]. Two [1][2].", found) == ["[1] docs/a.md: # A", "[2] docs/b.md: # B"]
    assert list_sources("Three [3]. Zero [0].", found) == [
        "[0] was never sent. Do not trust this citation.",
        "[3] was never sent. Do not trust this citation.",
    ]
    assert list_sources("The passages don't say.", found) == [
        "No passage was cited. Treat this answer as unsupported."
    ]


def test_uncovered_question_is_sent_and_reported_as_uncited(api, project, monkeypatch, capsys):
    question = "Can backups be encrypted?"
    assert f'"{question}"' in read_doc(DOC_PATH)
    api.answer = "The passages don't contain the answer."
    run_command(monkeypatch, "docs", question)
    assert len(api.requests) == 1
    assert "No passage was cited." in capsys.readouterr().out


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422, 429, 500])
def test_error_statuses_exit_with_a_hint(api, project, monkeypatch, script, status):
    api.status = status
    with pytest.raises(SystemExit) as exit_info:
        run_command(monkeypatch, "docs", command_question())
    message = str(exit_info.value)
    assert message.startswith(f"The xAI API returned {status}. ")
    assert script["HINTS"].get(status, "Try again later.") in message
    assert ERROR_TEXT in message, "the API's own message is shown"
    # The page says the SDK retries a 429 or a server error twice, and nothing else here.
    assert len(api.requests) == (3 if status in (429, 500) else 1)


def test_connection_failure_is_retried_then_explained(api, project, monkeypatch):
    api.offline = True
    with pytest.raises(SystemExit, match="Could not reach the xAI API"):
        run_command(monkeypatch, "docs", command_question())
    assert len(api.requests) == 3
    assert issubclass(openai.APITimeoutError, openai.APIConnectionError), "a timeout gets the same message"


def test_nothing_is_sent_without_a_match_or_with_wrong_arguments(api, project, monkeypatch):
    with pytest.raises(SystemExit, match="nothing was sent"):
        run_command(monkeypatch, "docs", "zebra quasar")
    with pytest.raises(SystemExit, match="Usage: python ask_docs.py"):
        run_command(monkeypatch, "docs")
    assert api.requests == []


def test_missing_key_raises_the_quoted_error(api, monkeypatch):
    monkeypatch.delenv("XAI_API_KEY")
    with pytest.raises(KeyError) as error:
        run(python_blocks()[0], "first_request.py")
    assert f"`KeyError: {error.value}`" in read_doc(DOC_PATH)
    # The page's reason for not using os.getenv: the SDK falls back to the OpenAI key.
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    assert openai.OpenAI(api_key=None, base_url="https://api.grok.com/v1").api_key == "openai-key"


def test_page_agrees_with_the_code_and_the_pinned_sdk(script):
    doc = read_doc(DOC_PATH)
    rows = table_under_heading(doc, "Common errors")
    documented = {int(row["What you see"]) for row in rows if row["What you see"].isdigit()}
    assert documented == set(script["HINTS"]), "the table and HINTS cover the same status codes"
    assert f"tested with version {openai.__version__}." in " ".join(doc.split())
    assert f"openai=={openai.__version__}" in (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "has not been run against the live xAI API" in " ".join(doc.split())
