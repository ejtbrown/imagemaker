import base64
import io
import os
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import imagemaker


class FakeStdin(io.StringIO):
    def isatty(self):
        return False


class StubModels:
    def list(self):
        return types.SimpleNamespace(
            data=[
                types.SimpleNamespace(id="model-a"),
                types.SimpleNamespace(id="model-b"),
            ]
        )


class StubImages:
    def __init__(self, payload: bytes):
        self.payload = payload
        self.last_kwargs = None

    def generate(self, **kwargs):
        self.last_kwargs = kwargs
        b64 = base64.b64encode(self.payload).decode("ascii")
        return types.SimpleNamespace(data=[types.SimpleNamespace(b64_json=b64)])


class StubOpenAI:
    def __init__(self, api_key=None):
        self.api_key = api_key
        self.models = StubModels()
        self.images = StubImages(b"fake-image-bytes")


def install_stub_openai(monkeypatch):
    module = types.SimpleNamespace(OpenAI=StubOpenAI)
    monkeypatch.setitem(os.sys.modules, "openai", module)


def write_credentials(tmp_path: Path, content: str):
    creds = tmp_path / ".openai"
    creds.write_text(content, encoding="utf-8")
    return creds


def test_load_api_key_single_line(tmp_path):
    creds = write_credentials(tmp_path, "sk-test")
    assert imagemaker.load_api_key(str(creds)) == "sk-test"


def test_load_api_key_key_value(tmp_path):
    creds = write_credentials(tmp_path, "OPENAI_API_KEY=sk-abc")
    assert imagemaker.load_api_key(str(creds)) == "sk-abc"


def test_load_api_key_json(tmp_path):
    creds = write_credentials(tmp_path, '{"api_key": "sk-json"}')
    assert imagemaker.load_api_key(str(creds)) == "sk-json"


def test_read_prompt_stdin():
    stdin = FakeStdin("hello world\n")
    assert imagemaker.read_prompt(None, stdin, stdin.isatty()) == "hello world"


def test_read_prompt_no_input_tty():
    stdin = io.StringIO("")
    try:
        imagemaker.read_prompt(None, stdin, True)
    except ValueError as exc:
        assert "No prompt provided" in str(exc)
    else:
        raise AssertionError("Expected ValueError")


def test_context_files_text_and_binary(tmp_path):
    text_file = tmp_path / "note.txt"
    text_file.write_text("hello", encoding="utf-8")
    bin_file = tmp_path / "blob.bin"
    bin_file.write_bytes(b"\x00\xff")
    contexts = imagemaker.load_context_files([str(text_file), str(bin_file)])
    assert contexts[0].kind == "text"
    assert contexts[0].content.strip() == "hello"
    assert contexts[1].kind == "base64"


def test_build_prompt_with_context(tmp_path):
    ctx = imagemaker.ContextFile(path="note.txt", kind="text", content="hello")
    prompt = imagemaker.build_prompt("base", [ctx])
    assert "[Context file: note.txt (text)]" in prompt
    assert "hello" in prompt


def test_list_models_runs(monkeypatch, tmp_path):
    install_stub_openai(monkeypatch)
    write_credentials(tmp_path, "sk-test")
    monkeypatch.setenv("HOME", str(tmp_path))
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = imagemaker.run(["--list-models"], stdin=FakeStdin(""), stdout=stdout, stderr=stderr)
    assert code == 0
    out = stdout.getvalue().strip().splitlines()
    assert out == ["model-a", "model-b"]


def test_generate_image_flow(monkeypatch, tmp_path):
    install_stub_openai(monkeypatch)
    write_credentials(tmp_path, "sk-test")
    monkeypatch.setenv("HOME", str(tmp_path))
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("a castle in fog", encoding="utf-8")
    output_file = tmp_path / "out.png"

    stdout = io.StringIO()
    stderr = io.StringIO()
    code = imagemaker.run(
        ["--input", str(prompt_file), "--model", "model-a", str(output_file)],
        stdin=FakeStdin(""),
        stdout=stdout,
        stderr=stderr,
    )
    assert code == 0
    assert output_file.read_bytes() == b"fake-image-bytes"
