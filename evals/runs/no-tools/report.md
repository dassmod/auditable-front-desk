# Eval run: no-tools

- Model: `an agent that never calls a tool (no model)`
- Runs per case: 1
- Started: 2026-12-25T13:41:44+06:00
- Commit: `4ab33ef`
- Prompt `199b6fe79680`, tools `25119a89e799`, cases `d5ddeae8c413`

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

A written script played the model's part in this run. It checks the cases, the scorer and the application code. It says nothing about a model.
