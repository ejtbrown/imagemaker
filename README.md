# imagemaker

A small, non-interactive Python 3 CLI that generates images via the OpenAI API. It is designed to work equally well for human users, Codex, and other automation.

This document is intended to be both human- and AI-readable and includes context for maintenance and extension.

## Quick summary

- Entry point: `imagemaker.py`
- Reads a prompt from stdin or `--input` file
- Optional context files are appended to the prompt
- Writes the generated image to the final positional argument
- Credentials are read from `~/.openai`
- Uses the OpenAI Python SDK (`pip install openai`)

## CLI usage

```
usage: imagemaker.py [-h] [--input FILE] [--context FILE] [--model MODEL]
                     [--list-models] [--credentials-file FILE] [--verbose]
                     [output]

Generate an image using OpenAI's API from a prompt read from stdin or a file.
The output image is written to the final positional argument.
```

### Examples

```
# stdin prompt, default model, output file
$ echo "A neon city skyline at dusk" | imagemaker.py out.png

# prompt file, extra context, custom model
$ imagemaker.py --input prompt.txt --context style.md --model chatgpt-image-latest out.png

# list all models visible to the API key
$ imagemaker.py --list-models
```

## Inputs and outputs

### Prompt input

- If `--input FILE` is provided, prompt is read from that file.
- Otherwise prompt is read from stdin.
- When stdin is a TTY and no `--input` is given, the program exits with an error (non-interactive design).
- Empty prompts are rejected.

### Context files

- Add with `--context FILE` (may be repeated).
- Each context file is appended to the prompt as:
  ```
  [Context file: path (text|base64)]
  <content>
  ```
- Text files are embedded as UTF-8 text.
- Binary files are base64-encoded.

This preserves a single prompt string that still works with the images API.

### Output

The final positional argument is the output path. The file is written as bytes returned by the API. If no output is provided, the tool exits with a nonzero code.

## Credentials

Default credentials file: `~/.openai`

Supported formats:

- Single line API key
- Key-value lines, e.g. `OPENAI_API_KEY=...`
- JSON with any of these keys: `api_key`, `OPENAI_API_KEY`, `openai_api_key`

The CLI also accepts `--credentials-file` to override the path.

## Models

- Default model: `chatgpt-image-latest`
- Use `--model MODEL` to override.
- `--list-models` prints all models available to the API key, as returned by the OpenAI Models API.

Note: The Models API does not provide a capability filter. Any filtering by image-capable models must be done locally with a curated allowlist.

## Error handling and exit codes

- `0` success
- `1` runtime error (API errors, missing credentials, prompt errors, etc.)
- `2` CLI usage error (missing output path)

Errors are printed to stderr. Use `--verbose` to re-raise exceptions and show stack traces.

## Testing

Tests are offline and use a stubbed OpenAI client so they are safe and inexpensive. Run:

```
pytest -q
```

Tests are located in `tests/test_imagemaker.py` and cover:

- Credential file parsing
- Prompt reading behavior
- Context file handling (text vs binary)
- Model listing behavior
- Image generation flow (stubbed)

## Code structure

- `imagemaker.py`
  - `build_parser()`: defines CLI and help text
  - `load_api_key()`: reads and parses the credentials file
  - `read_prompt()`: reads prompt from stdin or file
  - `load_context_files()`: loads context files as text or base64
  - `build_prompt()`: combines prompt + contexts
  - `get_client()`: constructs the OpenAI client
  - `list_models()`: lists available models
  - `generate_image()`: calls the images API and returns bytes
  - `run()`/`main()`: CLI entry point

- `tests/test_imagemaker.py`
  - Stubs the OpenAI client to avoid network usage
  - Covers all core behaviors

## Design notes

- Non-interactive by design. Errors guide the user to provide stdin or `--input`.
- Progress messages are printed to stderr so stdout can be used for machine parsing if needed.
- Context files are appended to the prompt instead of using additional API parameters to keep compatibility with current image generation APIs.
- Supports both b64 results and URL results from the API.

## Extending the tool

Ideas and guidance for future work:

- **Image-specific flags**: Add parameters for size/quality/format if the API or SDK supports them.
- **Model filtering**: Add `--list-image-models` with a curated allowlist from OpenAI docs.
- **Timeouts / retries**: Wrap API calls with retry logic for transient failures.
- **Metadata output**: Optional JSON sidecar with prompt, model, and timestamps.
- **Streaming progress**: If the API supports progress events, hook them into stderr.

When adding new API parameters, keep the CLI non-interactive and ensure `--help` remains complete and clear.

## Security considerations

- The credentials file is read from disk; it should be readable only by the user.
- Context files may contain sensitive data; they are embedded in the prompt and sent to the API.
- Avoid logging full prompts or API keys in error messages.

## Maintenance checklist

- Update the default model if OpenAI deprecates `chatgpt-image-latest`.
- Keep allowlists (if added) in sync with official docs.
- Ensure tests remain offline and deterministic.

