#!/usr/bin/env python3
"""CLI tool to generate images via OpenAI's API."""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import textwrap
import urllib.request
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple


DEFAULT_MODEL = "chatgpt-image-latest"
DEFAULT_CREDENTIALS_FILE = os.path.expanduser("~/.openai")


@dataclass
class ContextFile:
    path: str
    kind: str  # "text" or "base64"
    content: str


def eprint(*args: object, **kwargs: object) -> None:
    print(*args, file=sys.stderr, **kwargs)


def build_parser() -> argparse.ArgumentParser:
    description = (
        "Generate an image using OpenAI's API from a prompt read from stdin or a file.\n"
        "The output image is written to the final positional argument."
    )
    epilog = textwrap.dedent(
        """
        Examples:
          echo "A neon city skyline at dusk" | imagemaker.py output.png
          imagemaker.py --input prompt.txt --context style.md output.png
          imagemaker.py --list-models

        Credential file (~/.openai) formats supported:
          - Single line with the API key
          - KEY=VALUE lines (OPENAI_API_KEY=...)
          - JSON with api_key or OPENAI_API_KEY fields
        """
    ).strip()
    parser = argparse.ArgumentParser(
        prog="imagemaker.py",
        description=description,
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--input",
        "-i",
        metavar="FILE",
        help="Read prompt from FILE instead of stdin.",
    )
    parser.add_argument(
        "--context",
        "-c",
        metavar="FILE",
        action="append",
        default=[],
        help=(
            "Add FILE as extra context. Text files are embedded as-is; binary files are base64 encoded. "
            "May be repeated."
        ),
    )
    parser.add_argument(
        "--model",
        "-m",
        default=DEFAULT_MODEL,
        help=f"Model ID to use for image generation (default: {DEFAULT_MODEL}).",
    )
    parser.add_argument(
        "--list-models",
        action="store_true",
        help="List available models and exit.",
    )
    parser.add_argument(
        "--credentials-file",
        metavar="FILE",
        default=DEFAULT_CREDENTIALS_FILE,
        help="Path to credentials file (default: ~/.openai).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Include stack traces on errors.",
    )
    parser.add_argument(
        "output",
        nargs="?",
        help="Output image file path.",
    )
    return parser


def load_api_key(path: str) -> str:
    if not os.path.exists(path):
        raise FileNotFoundError(f"Credentials file not found: {path}")
    with open(path, "r", encoding="utf-8") as handle:
        raw = handle.read().strip()
    if not raw:
        raise ValueError(f"Credentials file is empty: {path}")

    # JSON format
    if raw.lstrip().startswith("{"):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in credentials file: {path}") from exc
        for key in ("api_key", "OPENAI_API_KEY", "openai_api_key"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()

    # KEY=VALUE lines or single line
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "#" in line:
            line = line.split("#", 1)[0].strip()
        if "=" in line:
            name, value = line.split("=", 1)
            if name.strip() in {"OPENAI_API_KEY", "api_key", "openai_api_key"}:
                if value.strip():
                    return value.strip()
        else:
            return line

    raise ValueError(f"No API key found in credentials file: {path}")


def read_prompt(input_path: Optional[str], stdin, stdin_isatty: bool) -> str:
    if input_path:
        with open(input_path, "r", encoding="utf-8") as handle:
            prompt = handle.read()
    else:
        if stdin_isatty:
            raise ValueError("No prompt provided. Use --input or pipe a prompt into stdin.")
        prompt = stdin.read()
    prompt = prompt.strip("\n")
    if not prompt.strip():
        raise ValueError("Prompt is empty.")
    return prompt


def is_text_bytes(data: bytes) -> bool:
    try:
        decoded = data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    # Heuristic: if it contains many control characters, treat as binary.
    control_chars = sum(1 for ch in decoded if ord(ch) < 9 and ch not in "\t\n\r")
    return control_chars == 0


def load_context_files(paths: Iterable[str]) -> List[ContextFile]:
    contexts: List[ContextFile] = []
    for path in paths:
        with open(path, "rb") as handle:
            data = handle.read()
        if is_text_bytes(data):
            content = data.decode("utf-8")
            contexts.append(ContextFile(path=path, kind="text", content=content))
        else:
            content = base64.b64encode(data).decode("ascii")
            contexts.append(ContextFile(path=path, kind="base64", content=content))
    return contexts


def build_prompt(base_prompt: str, contexts: Sequence[ContextFile]) -> str:
    if not contexts:
        return base_prompt
    parts = [base_prompt.rstrip()]
    for ctx in contexts:
        header = f"\n\n[Context file: {ctx.path} ({ctx.kind})]\n"
        parts.append(header + ctx.content)
    return "".join(parts)


def get_client(api_key: str):
    try:
        from openai import OpenAI  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "OpenAI Python package is required. Install with 'pip install openai'."
        ) from exc
    return OpenAI(api_key=api_key)


def list_models(client, stdout) -> None:
    models = client.models.list()
    items = getattr(models, "data", models)
    for model in items:
        model_id = getattr(model, "id", None) or model.get("id")
        if model_id:
            print(model_id, file=stdout)


def _extract_b64_image(response) -> Optional[str]:
    if response is None:
        return None
    data = getattr(response, "data", None) or response.get("data")
    if not data:
        return None
    first = data[0]
    if isinstance(first, dict):
        return first.get("b64_json") or first.get("b64")
    return getattr(first, "b64_json", None) or getattr(first, "b64", None)


def _extract_url_image(response) -> Optional[str]:
    data = getattr(response, "data", None) or response.get("data") if response else None
    if not data:
        return None
    first = data[0]
    if isinstance(first, dict):
        return first.get("url")
    return getattr(first, "url", None)


def generate_image(client, prompt: str, model: str) -> bytes:
    response = client.images.generate(
        model=model,
        prompt=prompt,
    )
    b64_data = _extract_b64_image(response)
    if b64_data:
        return base64.b64decode(b64_data)
    url = _extract_url_image(response)
    if not url:
        raise RuntimeError("Image generation returned no data.")
    with urllib.request.urlopen(url) as handle:
        return handle.read()


def run(argv: Optional[Sequence[str]] = None, stdin=None, stdout=None, stderr=None) -> int:
    parser = build_parser()
    if stdin is None:
        stdin = sys.stdin
    if stdout is None:
        stdout = sys.stdout
    if stderr is None:
        stderr = sys.stderr

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code)

    if args.list_models:
        try:
            eprint("Loading credentials...")
            api_key = load_api_key(args.credentials_file)
            client = get_client(api_key)
            list_models(client, stdout)
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"Error listing models: {exc}", file=stderr)
            if args.verbose:
                raise
            return 1

    if not args.output:
        print("Error: output file is required.", file=stderr)
        return 2

    try:
        eprint("Loading credentials...")
        api_key = load_api_key(args.credentials_file)
        eprint("Reading prompt...")
        prompt = read_prompt(args.input, stdin, stdin.isatty())
        eprint("Loading context files...")
        contexts = load_context_files(args.context)
        full_prompt = build_prompt(prompt, contexts)
        eprint(f"Generating image with model '{args.model}'...")
        client = get_client(api_key)
        image_bytes = generate_image(client, full_prompt, args.model)
        eprint(f"Writing image to {args.output}...")
        with open(args.output, "wb") as handle:
            handle.write(image_bytes)
        eprint("Done.")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=stderr)
        if args.verbose:
            raise
        return 1


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":
    main()
