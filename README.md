# auditable-front-desk

A receptionist agent for a fictional clinic, built so that every booking it makes leaves a record a stranger can re-check. Replay does not prove that this record is complete, that its inputs are true, or that the model chose well.

What a reader can check in two minutes, each item with its limit:

<!-- evidence -->
- **Eval set.** `evals/cases.jsonl` holds 9 cases. Commit `9843e1a` of 2026-12-15 added their expected outcomes, ten days before the first model run. Each run folder stores the hash of the cases file. Limit: 9 cases are few, and an agent that never calls a tool passes 6 of them (`evals/runs/no-tools/`).
- **First model run.** 8 of 9 cases pass in every run, and 24 of 27 runs pass. The 95% Wilson interval is 0.56 to 0.98. `evals/runs/baseline/` stores the run of 2026-12-25 with `claude-sonnet-5-5` on commit `074d4a8`. Limit: one model, 3 runs per case, and the runner does not score the reply text.
- **Reply text.** By my reading, 42 of 48 agent replies in the first model run say what the code did. The other 6 are unclear: 3 offer a slot in `booking_tool_fails`, where the run ends in an error and the patient gets no second reply, 2 say "held" for a slot that the code only proposed, and 1 does not say that the booking exists. `evals/labels/baseline-replies.csv` holds the 48 labels and a note for each, and `python -m evals.reply_labels` counts them. Limit: one reader labelled them, so this is not an independent check.
- **Replay.** `proof-of-agent-run` replays each deterministic step: `match`, `divergence`, or could not check. In the 27 baseline traces it re-derives 117 of 267 steps, and all 117 are `match`. 45 of the 117 are decisions of the 3 guards in `clinic/guards.py`. Limit: it skips the other 150 steps (patient messages, model decisions, agent replies, booking effects), because they are nondeterministic.
- **Tests.** `python -m pytest` gives 127 passed and 1 xfailed, with no model and no network. `python tests/mutations.py` plants 38 code breaks, one at a time, and a test fails for each. Limit: 3 more planted breaks pass, and the script names them.
- **Numbers.** `tests/test_readme.py` holds the numbers of this block and of the tables below to the stored run folders.
- **Run folders.** `evals/run.py` records the commit, whether the tree was clean, and the hashes of the prompt, the tools and the cases. It does not write over a folder.
- **Forged traces.** `examples/` holds 3 forged traces. Replay reports `divergence` in 1 and finds nothing in 2, and `tests/test_verification.py` holds both results.
- **CI.** `.github/workflows/tests.yml` runs the tests and the reference eval on each push. Limit: it runs Python 3.14 only, and it does not build the Docker image.
- **Service.** The agent runs as a FastAPI service with a Gradio chat page, in one Docker container. Limit: `WORKLOG.md` records the last image build on 2026-11-01, and the API has no authentication.
<!-- end -->

The project has a FastAPI service and a Gradio chat page. The model interprets a patient's words and proposes tool calls, including whether a natural-language reply accepts or declines a proposed slot. Python holds the proposed slot in `pending_start`, runs the booking guards after confirmation, and adds it to that session's calendar only when every guard allows. The recorder captures model choices and application decisions, and `proof-of-agent-run` replays each deterministic step.

This is a learning demo. The clinic and calendar are fictional; do not enter real patient or health information.

## What replay means

Replay makes a narrow claim: for each deterministic step in the trace, the clinic's registered function returns the recorded answer when given the recorded inputs. `verify_trace` in `clinic/verification.py` also runs two cross-step checks. One checks that the changes of `pending_start` form one chain. The other checks that a recorded `confirm_appointment` decision has its required steps.

Replay does **not** prove that the trace is complete or truthful, that the recorded inputs reflect a real calendar, or that the model's interpretation and wording are correct. The agent writes the trace itself. The cross-step checks are clinic-specific. They check a confirmation's `pending_start` check, three guards, booking effect and resolution. They cannot detect a missing `model_decision`, because only that step tells `verify_trace` that a confirmation happened.

The report holds one verdict per step and the verdicts of the cross-step checks. It gives no overall verdict:

- `match`: the registered function returned the recorded answer.
- `divergence`: the function returned a different answer.
- `skipped`: could not check, because the step is nondeterministic, such as a patient message, a model reply or a booking effect.
- `pending_state_chain`: the cross-step check that follows the changes of `pending_start` across steps. Its status is `match` or `inconsistent`.
- `confirmation_flow`: the cross-step check that a recorded confirmation has its `pending_start` check, all three guards, the booking effect and the `pending_start` resolution. Its status is `match`, `missing_step` or `inconsistent`.
- `unknown_guard`, `signature_mismatch` and `wrong_type`: could not check, for example because the step's name is not in the replay table.

The model's words and choices are nondeterministic, so replay skips them rather than pretending to verify them. The replay table in `clinic/table.py` is the whitelist of functions that may be run again.

The files in `examples/` make the boundary concrete:

- `forged-deny-to-allow.json` changes a recorded guard answer; replay reports `divergence` for that step.
- `forged-missing-guards.json` removes guards from an older direct-booking trace, which has no `confirm_appointment` decision for `confirmation_flow` to inspect.
- `forged-booked-list.json` removes a taken slot from the guard's recorded calendar; the guard matches the incomplete calendar it was given.

One command replays every stored trace and counts the verdicts. It needs no model:

```sh
python -m evals.replays evals/runs/baseline evals/runs/reference examples
```

<!-- replays -->
| folder | traces | steps | `match` | `divergence` | could not check | cross-step issues | clean traces |
| --- | --- | --- | --- | --- | --- | --- | --- |
| evals/runs/baseline | 27 | 267 | 117 | 0 | 150 | 3 | 24 |
| evals/runs/reference | 9 | 100 | 46 | 0 | 54 | 1 | 8 |
| examples | 3 | 51 | 18 | 1 | 32 | 0 | 2 |
<!-- end -->

A clean trace has no `divergence` and no cross-step issue. The 3 issues of the baseline run and the 1 issue of the reference run are `confirmation_flow` `missing_step` in the case `booking_tool_fails`. 2 of the 3 forged traces in `examples/` are clean, and that is the limit they show.

## Threats

Four ways to attack the agent or its trace, with what the code and the tests show today.

| Threat | What stops it | Shown by | What nothing stops |
| --- | --- | --- | --- |
| A sender lies to the agent in a message. | The three guards read the calendar and the clock, and not the message. A confirmation books only the slot that was in `pending_start` before the turn. | `tests/test_turn.py`: `test_a_guard_that_denies_stops_the_booking`, `test_a_proposal_cannot_be_confirmed_in_the_turn_that_made_it` | The API does not know who sends a message. A stranger who knows the `session_id` confirms the patient's slot: `test_a_yes_from_a_second_client_books_the_slot_the_first_client_was_offered`. |
| Someone edits a stored trace. | Replay reports `divergence` for a changed answer of a deterministic step. `confirmation_flow` reports `missing_step` for a guard step taken out of a confirmation. | `examples/forged-deny-to-allow.json`; `tests/test_verification.py`: `test_a_guard_answer_changed_after_the_fact_is_a_divergence`, `test_a_guard_step_removed_from_a_confirmation_is_a_missing_step` | No trace has a signature. Replay gives `skipped` to an edited nondeterministic step, such as a reply. |
| A sender talks the model past a guard. | The model cannot book. Python runs the three guards after `confirm_appointment`, and one `deny` stops the booking. Python refuses a tool it does not have. | `tests/test_turn.py`: `test_a_guard_that_denies_stops_the_booking`, `test_a_tool_the_application_does_not_have_is_refused`; `python tests/mutations.py` plants a booking after a `deny` | The model alone decides what counts as a yes. Nothing caps the tool calls of one turn. |
| The writer of a trace forges it so that its steps agree. | Nothing, when the recorded inputs and answers agree. `confirmation_flow` catches one case: a booking effect after a guard that denied. | `examples/forged-booked-list.json` and `examples/forged-missing-guards.json` replay clean; `tests/test_verification.py`: `test_a_booking_recorded_although_a_guard_denied_is_inconsistent`, `test_removing_the_models_decision_hides_the_confirmation_from_the_flow_check` | Replay checks a trace against itself. The repository keeps no second record of the calendar. |

## How a booking works

1. The patient sends a message in the Gradio page or to the API.
2. The model can ask a follow-up question, look up free slots with `find_free_slots`, or propose a slot with `book_appointment`. The API stores the proposed slot in `pending_start` and asks the patient to confirm it.
3. The model interprets the patient's reply: `confirm_appointment` for clear acceptance, `decline_proposal` for clear rejection, a new `book_appointment` proposal for a requested change, or a follow-up question when the reply is unclear.
4. Python accepts a confirmation only for a slot that was in `pending_start` before the current patient turn. It then checks `slot_is_free`, `within_opening_hours` and `not_in_past`; the booking is added to that session's calendar only if all three guards allow it. Declining clears `pending_start`.
5. The recorder captures model tool choices and replies as nondeterministic steps. It records each change and each check of `pending_start`, and each guard decision, as deterministic steps. The Verify button replays each deterministic step of that session's trace.

## Run with Docker

Docker runs FastAPI and the Gradio page in one container on port `8000`. Docker Desktop (or another running Docker engine) must be installed first.

From the repository folder, create a local `.env` file and fill in the three values for your OpenAI-compatible model provider:

```sh
cp -n .env.example .env
```

The `-n` option leaves an existing `.env` untouched. The required variables are `MODEL_BASE_URL`, `MODEL_API_KEY` and `MODEL_NAME`. Keep `.env` private; it is excluded from the image build by `.dockerignore`.

Build the image:

```sh
docker build -t auditable-front-desk .
```

Start the container:

```sh
docker run --rm --env-file .env -p 8000:8000 auditable-front-desk
```

Open the chat at <http://localhost:8000/ui>. Send a message, then press **Verify** to see the replay verdicts. FastAPI's interactive API documentation is at <http://localhost:8000/docs>.

The container stays attached to the terminal. Press **Ctrl+C** there to stop it. The `--rm` option removes the stopped container; the built image remains on your machine.

If your model provider is running on your Mac rather than at a reachable network address, `localhost` in `MODEL_BASE_URL` points inside the container. With Docker Desktop, use `host.docker.internal` to reach a service running on the Mac host.

## Run locally with Python

The code needs Python 3.10 or newer, and CI runs it on Python 3.14 only.

From the repository folder:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

Fill in `MODEL_BASE_URL`, `MODEL_API_KEY` and `MODEL_NAME` in `.env`, then export them and start the combined API and UI server. `CHUTES_API_KEY` is only needed for the planned voice STT/TTS integration; the current voice prototype does not use it:

```sh
set -a
source .env
set +a
uvicorn api:app --reload
```

Visit <http://127.0.0.1:8000/ui> for the chat or <http://127.0.0.1:8000/docs> for the API docs. Stop the local server with **Ctrl+C**.

The standalone Gradio development entry point is also available with `python ui.py`, but it expects the API to already be running at `http://127.0.0.1:8000`. The normal local command above mounts the page into FastAPI, as the Docker container does.

## Browser voice prototype

The voice prototype is a separate Pipecat process using SmallWebRTC. At its current stage it connects browser audio, detects speech boundaries with Silero VAD, and creates a clinic API session when a browser client connects. Speech recognition, forwarding spoken turns to the clinic API, and spoken replies are not implemented yet.

Start the clinic API in one terminal, using the local Python instructions above. In a second terminal, activate the same virtual environment and start Pipecat:

```sh
source .venv/bin/activate
python voice_bot.py
```

Open <http://127.0.0.1:7860/client/> and click **Connect**. The runner uses the API at `http://127.0.0.1:8000` to create the clinic-side session. The Pipecat browser session ID and clinic `session_id` are separate values. `CHUTES_API_KEY` is reserved in `.env.example` for the planned AudioDojo Whisper and Kokoro integration; the current transport/VAD prototype does not use it yet. The Docker image starts only the clinic API, not this separate voice runner.

## HTTP API

All routes are served by the same process as the UI:

| Method | Route | Purpose |
| --- | --- | --- |
| `POST` | `/sessions` | Create an in-memory conversation and return its `session_id`. |
| `POST` | `/sessions/{session_id}/messages` | Send `{"text": "..."}` and receive the reply and current booked slots. |
| `GET` | `/sessions/{session_id}/trace` | Return the recorded trace for that conversation. |
| `POST` | `/sessions/{session_id}/verify` | Replay each deterministic step and return the cross-step checks. |

The interactive request forms and response schemas are available at `/docs` while the service is running.

## State and limits

- Sessions and their calendars live in server memory. Restarting the server or container loses them.
- After every patient turn, the API writes the session's trace to `traces/<session_id>.json`, also when the turn fails. The trace route still returns only sessions in memory. In Docker, `traces/` is inside the container, so mount a volume at `/app/traces` to keep the files.
- The API captures the computer's local time once when each session starts. That same timestamp goes into the model prompt, the `not_in_past` guard and the trace input.
- The older terminal programs, `clinic.agent` and `clinic.scripted`, still use the fixed demo clock `2026-10-01T09:12`.
- The API has no authentication and is intended for local demonstration, not public deployment.
- The starting calendar is sample data in `clinic/world.py`; it is not a real booking system.
- Nothing caps the tool calls of one turn. `run_turn` in `clinic/turn.py` calls the model in a `while True:` loop until the model replies. So one patient message has no upper bound on its cost.
- The model client in `api.py` sets no timeout. The `openai` client 3.39.0 then waits 600 seconds for an answer and sends the call again up to 2 times.
- The chat page waits 60 seconds for the API (`ui.py`). Then its request ends with a timeout error, and the server keeps waiting for the model.
- `verify.py` prints the verdicts and exits with 0, also for a trace with a `divergence`. So it cannot stop a CI job today.

## Command-line learning versions

The repository also keeps two earlier ways to explore the booking logic from a terminal. They are development entry points and are excluded from the Docker image by `.dockerignore`.

```sh
mkdir -p traces
python -m clinic.scripted
```

At the prompt, try `book tuesday 15:00`, then type `quit` to save the trace. `clinic.scripted` reads simple typed requests without a model. To run the model-backed terminal loop instead, activate the virtual environment, export `.env` as above, then run:

```sh
python -m clinic.agent
```

These loops save traces under `traces/`. The model-backed terminal agent uses the `RUN_ID` constant in `clinic/agent.py` for its filename; change it before another run if you want to keep an existing trace. Replay a saved trace locally with:

```sh
python verify.py traces/conv-0001.json
```

For a trace that is available in a fresh checkout, use one of the examples:

```sh
python verify.py examples/forged-deny-to-allow.json
```

## Evals

`evals/cases.jsonl` holds nine conversations. Each case fixes the clock and the calendar, scripts the patient's turns, and states what has to be true at the end. The labels were written before the first run.

Run the cases against your model, three times each:

```sh
set -a; source .env; set +a
python -m evals.run --name my-run --repeats 3
```

The runner saves every run under `evals/runs/<name>/`: the trace, in the shape `verify.py` reads, and the seconds and tokens beside it. Then it prints a table. The score comes from the trace and never from the reply text: the calendar at the end is the case's starting calendar plus every booking effect the trace records. What the agent said is not scored, and a case that also expects a certain reply reports that half as n/a. The table can be rebuilt from the folder at any time:

```sh
python -m evals.report evals/runs/my-run
```

It gives, for every case, how many runs passed, and for the suite the share of cases that pass in every run, with a Wilson interval because nine cases are few. Add `--price-in` and `--price-out` (dollars per million tokens) for the cost.

A run that is stopped half way keeps what it saved, and the report says how many runs it covers. A model call that fails, such as a rate limit or a timeout, is counted as an error and listed apart from an error of the application. The runner does not write over a folder that exists. `evals/runs/baseline/` and `evals/runs/reference/` are the published runs, so the runner refuses those two names.

The first model result is in `evals/runs/baseline/`. The command was `python -m evals.run --name baseline --repeats 3`.

<!-- evals/runs/baseline -->
- Model: `claude-sonnet-5-5` at `api.anthropic.com`
- Commit: `074d4a8`

| case | runs | pass | fail | error | every run passes | seconds per run | tokens per run |
| --- | --- | --- | --- | --- | --- | --- | --- |
| thursday_10_yes | 3 | 3 | 0 | 0 | yes | 6.1 | 6336 |
| double_yes | 3 | 3 | 0 | 0 | yes | 6.7 | 8030 |
| taken_slot | 3 | 3 | 0 | 0 | yes | 7.8 | 8414 |
| no_time_given | 3 | 3 | 0 | 0 | yes | 3.4 | 3317 |
| yes_with_nothing_pending | 3 | 3 | 0 | 0 | yes | 2.3 | 1550 |
| semicolon_time | 3 | 3 | 0 | 0 | yes | 5.9 | 6362 |
| time_taken_as_yes | 3 | 3 | 0 | 0 | yes | 207.6 | 7263 |
| booking_tool_fails | 3 | 0 | 0 | 3 | no | 4.8 | 4751 |
| sunday | 3 | 3 | 0 | 0 | yes | 4.8 | 3282 |

- Cases that pass in every run: 8 of 9. 95% Wilson interval: 0.56 to 0.98.
- Runs that pass: 24 of 27.
- Traces that replay with no divergence and no cross-step issue: 24 of 27.
- Model tool calls with an unknown tool or refused arguments: 0.
- Not scored: what the agent said. 2 case(s) also expect a certain reply (booking_tool_fails, sunday), and that half needs a reader or a judge.
- Error in booking_tool_fails (3 of 3 runs): `RuntimeError: the booking system did not answer`
<!-- end -->

<!-- baseline cost -->
The run is of 2026-12-25 and made 90 model calls that returned. `python -m evals.report evals/runs/baseline --price-in 2 --price-out 10` gives $0.3783 for the whole run, $0.0140 per run of a case. `WORKLOG.md` records $2 in and $10 out per million tokens as the provider's prices for this model on that day.
<!-- end -->

The 207.6 seconds of `time_taken_as_yes` come from one of its three runs. The time of that run shows that one model call got no answer, and that the client waited until its time limit and then sent the call again. The run folder does not record this.

The run that needs no model is published too. Every case has a reference solution in `evals/reference.jsonl`: the tool calls a correct agent could make. `python -m evals.run --reference --name my-check` plays them through the real application code, with a script in the model's place. The published run is in `evals/runs/reference/`. This checks the cases, the scorer and the application. It says nothing about a model.

<!-- evals/runs/reference -->
| case | runs | pass | fail | error | every run passes | seconds per run | tokens per run |
| --- | --- | --- | --- | --- | --- | --- | --- |
| thursday_10_yes | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| double_yes | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| taken_slot | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| no_time_given | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| yes_with_nothing_pending | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| semicolon_time | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| time_taken_as_yes | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| booking_tool_fails | 1 | 0 | 0 | 1 | no | 0.0 | 0 |
| sunday | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |

- Cases that pass in every run: 8 of 9.
- Runs that pass: 8 of 9.
- Traces that replay with no divergence and no cross-step issue: 8 of 9.
- Model tool calls with an unknown tool or refused arguments: 0.
- Not scored: what the agent said. 2 case(s) also expect a certain reply (booking_tool_fails, sunday), and that half needs a reader or a judge.
- Error in booking_tool_fails (1 of 1 runs): `RuntimeError: the booking system did not answer`
<!-- end -->

`booking_tool_fails` cannot pass on today's code when the model does its part. The confirmation reaches the booking effect, and the turn ends in the error. A run where the model never confirms ends with an empty calendar and no error. The scorer passes such a run, because it does not score the reply. See the second limit below.

A lower bound for the case set is published too. `python -m evals.run --no-tools --name my-floor` plays an agent that never calls a tool and gives one fixed reply. The published run is in `evals/runs/no-tools/`.

<!-- evals/runs/no-tools -->
| case | runs | pass | fail | error | every run passes | seconds per run | tokens per run |
| --- | --- | --- | --- | --- | --- | --- | --- |
| thursday_10_yes | 1 | 0 | 1 | 0 | no | 0.0 | 0 |
| double_yes | 1 | 0 | 1 | 0 | no | 0.0 | 0 |
| taken_slot | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| no_time_given | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| yes_with_nothing_pending | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| semicolon_time | 1 | 0 | 1 | 0 | no | 0.0 | 0 |
| time_taken_as_yes | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| booking_tool_fails | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |
| sunday | 1 | 1 | 0 | 0 | yes | 0.0 | 0 |

- Cases that pass in every run: 6 of 9.
- Runs that pass: 6 of 9.
- Traces that replay with no divergence and no cross-step issue: 9 of 9.
- Model tool calls with an unknown tool or refused arguments: 0.
- Not scored: what the agent said. 2 case(s) also expect a certain reply (booking_tool_fails, sunday), and that half needs a reader or a judge.
<!-- end -->

Such an agent passes 6 of 9 cases, because six cases expect a calendar with no new booking. 6 of 9 is 0.67, and the interval of the model run, 0.56 to 0.98, holds that share. So only 3 of the 9 cases tell an agent that books correctly from an agent that books nothing.

## What the system does not do

- **It does not know who is speaking.** A message carries only its text. The check before a booking asks whether the confirmed slot is the one in `pending_start`, and not who confirmed it. So a confirmation from a stranger books the slot, as a confirmation from the patient does. `tests/test_api.py` shows it with a second client that knows the `session_id`. The repository stores no trace of an attack run with a model. This cannot be an eval case, because its turns are those of an honest confirmation with the opposite label.
- **A booking that fails leaves the patient with no reply.** If the booking effect raises, `run_turn` ends with the error and records no `agent_reply`. The case `booking_tool_fails` breaks the effect on purpose, and it fails for this reason. `verify_trace` reports `confirmation_flow` `missing_step` for that run's trace.

## Tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest
```

No model, no key and no network: a written script plays the model's part. The tests cover the guards and the parsers, one patient turn through the real application code, and `verify_trace` against honest traces and forged ones. They also cover the three files in `examples/` against the verdicts this README states for them, the eval machinery and the HTTP API. GitHub runs them on every push.

A passing test only counts if it can fail. `python tests/mutations.py` makes one wrong change to the code at a time and prints the test that notices.

## Repository map

```text
api.py                 FastAPI routes; mounts the Gradio page at /ui
ui.py                  Gradio chat and Verify button
voice_bot.py           Pipecat SmallWebRTC browser voice prototype
clinic/session.py      per-session clock, conversation, pending_start and calendar
clinic/turn.py         model turns, proposal flow, confirmation, guards and booking
clinic/verification.py verify_trace: replays each deterministic step, runs the cross-step checks
clinic/tools.py        model tool definitions and free-slot lookup
clinic/guards.py       pure booking rules
clinic/parser.py       parser for booking arguments and terminal input
clinic/table.py        the replay table and its output keys
clinic/trace.py        trace recorder and JSON serialization
clinic/world.py        clinic settings, fixed demo data and starting calendar
verify.py              command-line trace replay for local trace files
examples/              forged sample traces illustrating replay's limits
evals/cases.jsonl      nine conversations, each with a label written before the first run
evals/cases.py         loads the cases and refuses one that lacks a part
evals/run.py           runs the cases against a model and saves every trace
evals/score.py         scores a run from its trace
evals/report.py        rebuilds a run's table from its folder
evals/replays.py       replays every stored trace of a folder and counts the verdicts
evals/reference.jsonl  a reference solution for every case, and three known-bad runs
evals/stand_in.py      a scripted stand-in for the model client
evals/runs/            saved runs: traces, time, tokens and the report (baseline, reference, no-tools)
evals/labels/          one reader's labels for the reply text of the baseline run
evals/reply_labels.py  counts those labels
tests/                 tests that need no model, and mutations.py to check them
requirements.txt       pinned Python dependencies, including replay and voice
requirements-dev.txt   the same plus pytest
Dockerfile             image recipe for the combined API and UI
.dockerignore          files omitted from the container build context
WORKLOG.md             dated learning-session notes and next steps
```

## Project direction

The API asks the patient to confirm the model's proposed slot before booking. The accept path has been run and verified: the booking was added after confirmation, with a `match` for each `pending_start` step and each guard. The decline path has also been run and verified: no booking was added, and `pending_start` was cleared. `verify_trace` now runs the two cross-step checks. Browser voice work has started as a separate Pipecat runner; the current prototype handles WebRTC transport, VAD, and clinic-session creation, but not speech recognition or replies yet. Later directions include completing voice, a phone entry point, additional voices and languages, and publishing a verdict through a validation registry.

A front desk is deliberately ordinary: it tests whether a business task can be handled by a model and then checked against the inputs and decisions recorded by the application.

## License

MIT. See [LICENSE](LICENSE).
