"""Evaluate VoiceCRM structured extraction against a local Ollama model."""

import argparse
import json
from pathlib import Path
from statistics import mean
from time import perf_counter
from urllib.error import URLError
from urllib.request import Request, urlopen

DATASETS = Path(__file__).resolve().parent / "datasets"
FIELDS = ("search_term", "name", "account_name", "amount", "close_date", "stage_name")
AGENTS = {"search": "search", "create": "form", "update": "search"}
PROMPT = """Extract a structured CRM opportunity request from the user's text.
Return a JSON object containing intent, fields, and first_agent.
intent is search, create, or update. first_agent is search or form.
Search and update start with the search agent. Creation starts with the form agent.
For search and update put the opportunity lookup text in search_term.
Preserve company names, qualifiers, and explicitly quoted record names.
For an unquoted renewal description, CRM lookup titles use "Renouvellement"
followed by the company name and any qualifier, even when the request is in English.
For example, "Find the Northwind renewal opportunities" uses search_term
"Renouvellement Northwind". "Set the Northwind Standard renewal amount to 9,000"
uses intent "update", first_agent "search", and fields containing
search_term "Renouvellement Northwind Standard" and amount "9000".
An update starts by finding the existing opportunity, even when a new value is given.
For creation put the new opportunity name in name.
Allowed fields: search_term, name, account_name, amount, close_date, stage_name.
Use international YYYY-MM-DD dates and numeric decimal amounts without separators.
Put all extracted values inside fields. The only top-level keys are intent,
fields, and first_agent. Omit fields for information the user did not provide. Never guess a missing amount.
"""


RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"enum": list(AGENTS)},
        "first_agent": {"enum": ["search", "form"]},
        "fields": {
            "type": "object",
            "properties": {field: {"type": "string"} for field in FIELDS},
            "additionalProperties": False,
        },
    },
    "required": ["intent", "fields", "first_agent"],
    "additionalProperties": False,
}


def load_cases():
    originals = json.loads((DATASETS / "opportunity_scenarios.json").read_text("utf-8"))
    variants = json.loads((DATASETS / "sprint3_variants.json").read_text("utf-8"))
    cases = []
    for original in originals:
        identifier = original["id"]
        language = "en" if identifier == "search_ambiguous" else "fr"
        phrases = [(language, original["utterance"]), *variants[identifier]]
        for index, (language, phrase) in enumerate(phrases):
            cases.append({
                "id": identifier if index == 0 else f"{identifier}_{index}",
                "baseline": index == 0,
                "language": language,
                "text": phrase,
                "expected": original["expected_extraction"],
            })
    return cases


def ask_model(ollama_url, model, text, *, timeout=180):
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": text},
        ],
        "format": RESPONSE_SCHEMA,
        "stream": False,
        "options": {"temperature": 0},
    }
    request = Request(
        f"{ollama_url.rstrip('/')}/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)["message"]["content"]


def normalize_fields(fields):
    from decimal import Decimal, InvalidOperation
    import unicodedata

    if not isinstance(fields, dict) or set(fields) - set(FIELDS):
        raise ValueError("Invalid fields object")
    normalized = {}
    for name, value in fields.items():
        if value is None:
            continue
        if name == "amount":
            if not isinstance(value, (str, int, float)) or isinstance(value, bool):
                raise ValueError("Invalid amount")
            try:
                amount = Decimal(str(value))
            except InvalidOperation as exc:
                raise ValueError("Invalid amount") from exc
            if not amount.is_finite():
                raise ValueError("Invalid amount")
            normalized[name] = amount
        elif isinstance(value, str):
            normalized[name] = " ".join(unicodedata.normalize("NFC", value).split()).casefold()
        else:
            raise ValueError(f"Invalid {name}")
    return normalized


def score_case(case, raw, elapsed_ms):
    expected = case["expected"]
    try:
        actual = json.loads(raw)
        if not isinstance(actual, dict) or not {"intent", "fields", "first_agent"} <= actual.keys():
            raise ValueError("Missing response keys")
        fields_match = normalize_fields(actual["fields"]) == normalize_fields(expected["fields"])
        error = None
    except ValueError as exc:
        actual = {}
        fields_match = False
        error = str(exc)

    return {
        **case,
        "raw_response": raw,
        "intent_ok": actual.get("intent") == expected["intent"],
        "fields_ok": fields_match,
        "first_agent_ok": actual.get("first_agent") == AGENTS[expected["intent"]],
        "latency_ms": elapsed_ms,
        "response_error": error,
    }


def summarize(rows):
    metrics = {
        "case_count": len(rows),
        "mean_latency_ms": mean(row["latency_ms"] for row in rows),
        "response_error_count": sum(row["response_error"] is not None for row in rows),
    }
    for key in ("intent", "fields", "first_agent"):
        metrics[f"{key}_accuracy"] = mean(row[f"{key}_ok"] for row in rows)
    passed = lambda row: row["intent_ok"] and row["fields_ok"] and row["first_agent_ok"]
    metrics["full_case_accuracy"] = mean(passed(row) for row in rows)
    metrics["baseline_cases_passed"] = sum(passed(row) for row in rows if row["baseline"])
    metrics["baseline_case_count"] = sum(row["baseline"] for row in rows)
    for language in {row["language"] for row in rows}:
        metrics[f"{language}_full_case_accuracy"] = mean(
            passed(row) for row in rows if row["language"] == language
        )
    return metrics


def evaluate(args):
    rows = []
    cases = load_cases()
    if args.baseline_only:
        cases = [case for case in cases if case["baseline"]]
    for case in cases:
        start = perf_counter()
        print(f"En cours : {case['id']}", flush=True)
        try:
            raw = ask_model(
                args.ollama_url, args.model, case["text"], timeout=args.timeout
            )
        except TimeoutError as exc:
            raise TimeoutError(
                f"Ollama did not respond within {args.timeout} seconds "
                f"for {case['id']}."
            ) from exc
        rows.append(score_case(case, raw, (perf_counter() - start) * 1000))
        print(f"{len(rows):02d} | {case['id']}", flush=True)
    metrics = summarize(rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(
        {"model": args.model, "metrics": metrics, "cases": rows},
        ensure_ascii=False, indent=2,
    ), encoding="utf-8")
    print(json.dumps(metrics, indent=2))

    if args.mlflow_uri:
        import mlflow

        mlflow.set_tracking_uri(args.mlflow_uri)
        mlflow.set_experiment("voicecrm-sprint-3")
        with mlflow.start_run(run_name=args.model) as run:
            mlflow.log_params({
                "model": args.model,
                "temperature": 0,
                "dataset": "sprint3-v1-baseline" if args.baseline_only else "sprint3-v1",
                "prompt_version": "2",
            })
            mlflow.log_metrics(metrics)
            mlflow.log_text(PROMPT, "prompt.txt")
            mlflow.log_artifact(str(args.output))
            print(f"MLflow run: {run.info.run_id}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--ollama-url", default="http://localhost:11434")
    parser.add_argument("--mlflow-uri", default=None)
    parser.add_argument("--timeout", type=int, default=180, help="Ollama timeout in seconds")
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    try:
        evaluate(args)
    except (URLError, TimeoutError) as exc:
        parser.exit(1, f"Could not query the Ollama model: {exc}\n")
