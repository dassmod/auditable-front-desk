# Eval run: baseline

- Model: `claude-sonnet-5-5` at `api.anthropic.com`
- Runs per case: 3
- Started: 2026-12-25T09:21:14+06:00
- Commit: `074d4a8`
- Prompt `199b6fe79680`, tools `25119a89e799`, cases `d5ddeae8c413`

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

The interval is over cases. Runs of one case are not independent of each other, so the share of passing runs gets no interval.
