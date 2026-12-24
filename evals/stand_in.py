"""
A stand-in for the model client that plays a script.

`run_turn` asks its client for the next move the way it asks a real model:
`client.chat.completions.create(...)`. This client answers with the next
action of a script written in advance, so a case can run through the real
application code with no model, no key and no network. The reference
solutions in reference.jsonl run this way, and so do the tests.
"""

import json
from pathlib import Path
from types import SimpleNamespace

REFERENCE_PATH = Path(__file__).parent / "reference.jsonl"


class ScriptExhausted(AssertionError):
    """The application asked the script for one more move than it holds."""


class ScriptedClient:
    """
    Plays a list of actions, one per model call.

    An action is {"say": text} for a reply, or {"tool": name, "arguments":
    {...}} for a tool call. {"tool": name, "arguments_text": "..."} sends the
    arguments as raw text, for a call whose arguments are not valid JSON.
    """

    def __init__(self, actions):
        self.actions = list(actions)
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        # so that client.chat.completions.create(...) lands on create below
        self.chat = self
        self.completions = self

    def create(self, model=None, messages=None, tools=None):
        if not self.actions:
            raise ScriptExhausted("the script has no action left for this model call")

        action = self.actions.pop(0)
        self.calls += 1

        if "say" in action:
            message = SimpleNamespace(content=action["say"], tool_calls=None)
        else:
            arguments = action.get("arguments_text")
            if arguments is None:
                arguments = json.dumps(action.get("arguments", {}))
            call = SimpleNamespace(
                id=f"call-{self.calls}",
                function=SimpleNamespace(name=action["tool"], arguments=arguments),
            )
            message = SimpleNamespace(content=None, tool_calls=[call])

        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)


def load_reference(path=REFERENCE_PATH):
    """Return {case id: {"solution": turns, "known_bad": turns or None, ...}}."""
    reference = {}
    with open(path, encoding="utf-8") as lines:
        for line in lines:
            if line.strip():
                entry = json.loads(line)
                reference[entry["id"]] = entry
    return reference


def flatten(turns):
    """Join the actions of every turn into the one list a ScriptedClient plays."""
    return [action for turn in turns for action in turn]
