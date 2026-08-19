# Chatbot Golden Dataset

The golden dataset is the source of truth for chatbot behavior across every
registered ServerSense capability. It contains at least two paraphrased
questions per capability, a human-readable expected answer, and deterministic
assertions used to compare the application response.

## Files

- `golden_chatbot_dataset.json`: questions and expected-answer contracts.
- `evaluate_chatbot_answers.py`: authenticated API runner and comparator.
- `temp_exports/chatbot_golden_evaluation.json`: checkpointed run report.

## Validate Before Running

```powershell
./nmonenv/Scripts/python.exe -u testing_scripts/evaluate_chatbot_answers.py --validate-dataset
```

Validation fails when a case has an unknown capability or intent, duplicate ID
or question, missing expected answer, malformed assertion, or when any supported
capability (including `unsupported`) has fewer than two cases.

## Run Evaluations

Run the complete corpus:

```powershell
./nmonenv/Scripts/python.exe -u testing_scripts/evaluate_chatbot_answers.py --output temp_exports/chatbot_golden_evaluation.json
```

Run one case or category:

```powershell
./nmonenv/Scripts/python.exe -u testing_scripts/evaluate_chatbot_answers.py --name cpu_morning_spike_baseline
./nmonenv/Scripts/python.exe -u testing_scripts/evaluate_chatbot_answers.py --category forecast
```

The equivalent VS Code tasks are `Validate golden chatbot dataset` and
`Evaluate golden chatbot dataset`.

## Add Future Cases

Add an object to the dataset's `cases` array:

```json
{
  "id": "unique_case_name",
  "capability": "forecast",
  "category": "forecast",
  "question": "How soon will disk reach its limit on prod-server-01?",
  "expected_answer": "A disk capacity projection with threshold timing and uncertainty.",
  "assertions": {
    "intents": ["forecast"],
    "required_paths": ["capacity_forecasts"],
    "answer_any": ["forecast", "projection"],
    "answer_all": ["disk"],
    "forbidden_answer": ["not available"]
  }
}
```

Use assertions for stable facts and response structure, not full-string equality.
Timestamps, generated file IDs, and explanatory wording can vary while intent,
measured facts, evidence fields, and hallucination boundaries must remain stable.

Assertion fields:

- `intents`: accepted application intent labels.
- `required_paths`: response fields that must be present and non-empty.
- `forbidden_paths`: response fields that must be absent or empty.
- `answer_any`: at least one phrase must appear.
- `answer_all`: every phrase must appear.
- `forbidden_answer`: no listed phrase may appear.

Always provide a concise `expected_answer` so reviewers can compare the intended
behavior with the actual answer stored in the report.

## Read The Report

The JSON report is rewritten after every case, so interrupted runs retain all
completed results. Each result includes the question, expected answer, actual
answer, actual intent, assertion failures, elapsed time, and metadata keys.
`by_capability` provides passed, failed, completed, and total counts for each
capability. The evaluator exits nonzero when any contract fails.