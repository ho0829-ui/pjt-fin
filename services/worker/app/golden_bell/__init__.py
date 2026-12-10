"""Golden bell (F-GB) Worker: grade `gb:{id}:answers` and finalize ended events.

`grader` is the consumer loop (run next to the content loop by `app.runner.serve`),
`finalize` the end-of-event transaction. Rules: 04-api.md §4 `gb:{id}:answers`, D45.
"""
