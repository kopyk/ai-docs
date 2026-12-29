---
title: "Cookbook: Answer Questions From Your Docs With the xAI API"
description: Step-by-step Python cookbook that makes a first request to the xAI API, answers questions from Markdown files with numbered citations, and handles the common errors.
sidebar_label: xAI API cookbook
hide_title: true
---

import AboutSample from '@site/src/components/AboutSample';

<p className="eyebrow">AI · Tutorial</p>

# Cookbook: Answer Questions From Your Docs With the xAI API

In this cookbook, you build a command-line script that answers a question from a folder of Markdown
files. The script sends a few numbered passages to Grok, asks for a citation after each statement,
and checks that every cited number matches a passage it sent.

**Time:** about 20 minutes  
**You'll learn:** how to make a first request to the xAI API, how to ask for citations you can check, and what the common errors mean.

<AboutSample
  audience="Python developers who have not used the xAI API before and want a working script in about 20 minutes."
  docType="Cookbook-style tutorial: a first request, then one small script built in steps, a table of errors, limits, and sources."
  approach="One task from start to finish. Retrieval is kept to a few lines so the page can focus on the request, the citations, and the errors. API details come from xAI's documentation, linked under Sources."
  proofs={['Code tested in CI']}>

[A test](https://github.com/kopyk/ai-docs/blob/main/tests/test_xai_cookbook.py) runs the Python blocks on this page as printed on every change. It uses the real `openai` package with a stub in place of the network, so it never contacts the xAI API.

</AboutSample>

:::note[What was and wasn't checked]
The code on this page is tested against stubbed responses. It has not been run against the live xAI
API. The endpoint, model name, and error codes were checked against xAI's documentation on
December 29, 2026. Check the [sources](#sources) for changes before you rely on them.
:::

## Before you begin

You need:

- Python 3.10 or later
- An xAI account with credits, and an API key from the [xAI Console](https://console.x.ai)

You don't need your own docs. Step 3 gives you a small file to test with.

## Step 1: Set up the project

1. Create a folder and a virtual environment:

   ```bash
   mkdir ask-grok && cd ask-grok
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. Install the OpenAI Python SDK:

   ```bash
   pip install openai
   ```

   The xAI API accepts requests from this SDK when you change the base URL. The code on this page is
   tested with version 3.76.1.

3. Set your API key as an environment variable:

   ```bash
   export XAI_API_KEY="your-key-here"
   ```

:::warning
Never paste your API key into your code or commit it to Git. Anyone with the key can make requests billed to your account.
:::

## Step 2: Make a first request

Start with the smallest request that works. If something is wrong with your key or your network,
you find out here.

Create `first_request.py`:

```python
import os

from openai import OpenAI

client = OpenAI(
    api_key=os.environ["XAI_API_KEY"],
    base_url="https://api.grok.com/v1",
)
response = client.responses.create(
    model="grok-4.7",
    input="In one sentence, what is a changelog?",
)
print(response.output_text)
```

Run it:

```bash
python first_request.py
```

You should see one sentence. The wording changes from run to run.

- **`base_url`** sends the request to xAI instead of OpenAI. Older examples may show `api.x.ai`. This page uses the address in xAI's current quickstart.
- **`os.environ["XAI_API_KEY"]`** stops the script if the key isn't set. With `os.getenv`, the SDK would get no key and fall back to `OPENAI_API_KEY`, which could send your OpenAI key to xAI.
- **`output_text`** joins the text parts of the response. The full response is a list of items that can also include the model's reasoning.

## Step 3: Add a file to ask about

Create a `docs` folder, and save this as `docs/backup-tool.md`. The tool is fictional.

```markdown
# Backup tool

The backup tool copies a project folder to a second disk.

## Schedule

Backups run every night at 02:00. Change the time in `backup.toml`.

## Retention

Backups are kept for 30 days. Older backups are deleted automatically.

## Restore

To restore a project, run `backup restore` and choose a date.
```

A fictional tool makes a good test. The model can't know the answers from its training, so a correct
answer has to come from the file.

## Step 4: Find the passages to send

Create `ask_docs.py` and add:

```python
import os
import re
import sys
from pathlib import Path

import openai

def load_passages(folder):
    """Return a list of (source, text) pairs, one per Markdown section."""
    passages = []
    for path in sorted(Path(folder).rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        for chunk in re.split(r"\n(?=#{1,6} )", text):
            if chunk.strip():
                passages.append((str(path), chunk.strip()))
    return passages

def words(text):
    """Return the distinct words of four or more characters, in lowercase."""
    return set(re.findall(r"[a-z0-9]{4,}", text.lower()))

def find_passages(passages, question, k=3):
    """Return up to k passages that share the most words with the question."""
    scored = [(len(words(question) & words(text)), source, text) for source, text in passages]
    scored = [item for item in scored if item[0] > 0]
    scored.sort(key=lambda item: item[0], reverse=True)
    return [(source, text) for _, source, text in scored[:k]]
```

This splits each file at its headings and keeps the three sections that share the most words with
the question. It matches exact words only. The [RAG tutorial](./rag-tutorial) explains retrieval and
its trade-offs in more detail.

## Step 5: Ask for an answer with citations

Number the passages, then tell the model to cite the numbers. Add to `ask_docs.py`:

```python
SYSTEM_PROMPT = """Answer the question using only the numbered passages.
After each statement, cite the passage it came from, like [1].
Put one number in each pair of brackets.
If the passages don't contain the answer, say so and don't cite anything."""

def ask(question, found):
    context = "\n\n".join(
        f"[{number}] {source}\n{text}" for number, (source, text) in enumerate(found, start=1)
    )
    client = openai.OpenAI(
        api_key=os.environ["XAI_API_KEY"],
        base_url="https://api.grok.com/v1",
    )
    response = client.responses.create(
        model="grok-4.7",
        store=False,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"{context}\n\nQuestion: {question}"},
        ],
    )
    return response.output_text
```

- **Numbers instead of file names** are short, so they are easy for the model to repeat and easy for your code to check.
- **"Say so and don't cite anything"** gives the model an honest way out when the passages don't have the answer.
- **`store=False`** turns off response storage. By default, xAI stores responses for 30 days. This script never reads them back, and your docs may be private.

## Step 6: Check the citations

A model can cite a passage that doesn't exist. Compare each number with the passages you sent. Add
to `ask_docs.py`:

```python
def list_sources(answer, found):
    """Return one line per cited number, and flag numbers that were never sent."""
    cited = sorted({int(number) for number in re.findall(r"\[(\d+)\]", answer)})
    if not cited:
        return ["No passage was cited. Treat this answer as unsupported."]
    lines = []
    for number in cited:
        if 1 <= number <= len(found):
            source, text = found[number - 1]
            lines.append(f"[{number}] {source}: {text.splitlines()[0]}")
        else:
            lines.append(f"[{number}] was never sent. Do not trust this citation.")
    return lines
```

This check has a limit. It proves that the passage exists, not that the passage supports the
statement. Read the passage to confirm that.

## Step 7: Handle errors and run it

Add the hints and the entry point to the end of `ask_docs.py`:

```python
HINTS = {
    400: "Check the request, and check that XAI_API_KEY is correct.",
    401: "Check that XAI_API_KEY is a valid key.",
    403: "Your key or team doesn't have permission. Ask your team admin.",
    404: "Check the model name and the base URL.",
    422: "A field in the request has the wrong format.",
    429: "You reached the rate limit. Wait, then try again.",
}

def main():
    if len(sys.argv) != 3:
        sys.exit('Usage: python ask_docs.py FOLDER "QUESTION"')
    folder, question = sys.argv[1], sys.argv[2]
    found = find_passages(load_passages(folder), question)
    if not found:
        sys.exit("No passage matches the question, so nothing was sent.")
    try:
        answer = ask(question, found)
    except openai.APIStatusError as error:
        hint = HINTS.get(error.status_code, "Try again later.")
        sys.exit(f"The xAI API returned {error.status_code}. {hint}\n{error.response.text}")
    except openai.APIConnectionError:
        sys.exit("Could not reach the xAI API, or it took too long. Check your connection.")
    print(answer)
    print("\nPassages cited:")
    print("\n".join(list_sources(answer, found)))

if __name__ == "__main__":
    main()
```

Then ask a question:

```bash
python ask_docs.py docs "How long are backups kept?"
```

You should see an answer of 30 days with a citation, then a line like this one:

```text
[1] docs/backup-tool.md: ## Retention
```

Now ask something the file doesn't cover, such as `"Can backups be encrypted?"`. The model should
say that the passages don't contain the answer, and the script should report that no passage was cited.

## Common errors

| What you see | Cause | Fix |
|--------------|-------|-----|
| `KeyError: 'XAI_API_KEY'` | The key isn't set in this terminal | Repeat [Step 1](#step-1-set-up-the-project), item 3, then run the script again |
| 400 | The request is invalid, or the API key is incorrect | Check the key first, then the request |
| 401 | The key is missing from the request or isn't valid | Create a new key in the xAI Console |
| 403 | The key or team doesn't have permission, or is blocked | Ask your team admin for access |
| 404 | The model doesn't exist, or the URL is misspelled | Compare `model` and `base_url` with [Step 2](#step-2-make-a-first-request) |
| 422 | A field in the request has the wrong format | Compare the request with the API reference |
| 429 | You reached the rate limit | Wait and try again, or raise the limit in the xAI Console |

An incorrect key can return 400 as well as 401. That is why the script catches `APIStatusError`,
which covers every error status, instead of only `AuthenticationError`.

You don't need your own retry loop for a script this small. The SDK retries a 429, a server error, or
a failed connection twice before it raises an error.

## Limits

- Retrieval matches exact words. A question about "snapshots" won't find a passage about "backups."
- The citation check doesn't judge whether the answer is right. To measure that, use a test set such as the one in the [LLM evaluation rubric](./eval-rubric).
- Model names change. If you get a 404, check the models page before you change anything else.

## Sources

API details on this page come from these xAI documentation pages, read on December 29, 2026.
Links to `docs.x.ai` now redirect to this site, which is branded SpaceXSI Docs.

- [Quickstart](https://docs.grok.com/developers/quickstart): API key, environment variable, SDK, base URL, and first request
- [Generate text](https://docs.grok.com/developers/model-capabilities/text/generate-text): system messages, response items, and response storage
- [Models](https://docs.grok.com/developers/models): current model name
- [Responses API reference](https://docs.grok.com/developers/rest-api-reference/inference/responses): response fields
- [Debugging errors](https://docs.grok.com/developers/debugging): status codes, causes, and fixes

The retry count, the `OPENAI_API_KEY` fallback, and the exception names come from the `openai` package itself. The test checks them.
