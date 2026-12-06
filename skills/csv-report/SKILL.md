---
name: csv-report
description: Summarise a CSV file into a markdown report (row count, per-column stats, group-by totals).
---
# CSV report

1. Run `python .skills/csv-report/summarize.py <csv> [group_column] [value_column]` in the sandbox.
2. Save the printed markdown to the report path the task asks for (fs_write).
3. Double-check totals by reading the CSV yourself if the numbers look surprising.
