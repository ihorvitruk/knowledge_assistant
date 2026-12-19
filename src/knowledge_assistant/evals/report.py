"""The report of a run (`report.md`) and the lines of a comparison, ready to print."""

from knowledge_assistant.evals.compare import GATED, Comparison, GateResult
from knowledge_assistant.evals.scoring import METRICS


def _value(value: float | None) -> str:
    return "–" if value is None else f"{value:.2f}"


def run_report(scores: dict, gate: GateResult | None) -> str:
    run, summary = scores["run"], scores["summary"]
    lines = [
        f"# Eval run {run['name']}",
        "",
        f"- date: {run['created']}; code: {run['commit']}{' (with changes not committed)' if run.get('dirty') else ''}",
        f"- mode: {run['mode']}; answer provider: {run.get('answer_provider', 'ollama')}; answer model: {run['answer_model']}; "
        f"keywords: {run.get('keywords_provider', 'ollama')} {run.get('keywords_model', run['answer_model'])}; thinking: {run['thinking'] or 'the default'}",
        f"- search: top {run['top']} to the model, {run['depth']} measured; candidates {run['candidates']}, rrf_k {run['rrf_k']}; prompt {run['prompt_hash']}",
        f"- judge: {run['judge']} via {run.get('judge_via', 'claude-cli')} (prompts {run['judge_version']}); question set {run['set_hash']}, {summary['questions']} questions",
        f"- answered {summary['answered']}, judged {summary['judged']}; median {summary['seconds_median']} s an answer, "
        f"{summary['seconds_total']} s in all; mean prompt {summary['prompt_tokens_mean']} tokens, answer {summary['completion_tokens_mean']} tokens",
        "",
    ]
    failed = summary.get("failed") or {}
    if failed:
        lines += [f"- **failed {len(failed)} of {summary['questions']}** (no answer; they count in no metric): " + ", ".join(sorted(failed)), ""]
        lines += [f"  - {qid}: {reason}" for qid, reason in sorted(failed.items())] + [""]
    if gate is not None:
        lines += [f"## Gate: {'PASSED' if gate.passed else 'FAILED'}", ""]
        lines += [f"- {reason}" for reason in gate.reasons] or ["- no metric is worse than the baseline beyond the noise; no made-up answer"]
        lines.append("")
    lines += ["## Totals", "", "| metric | mean | questions | meaning |", "| --- | --- | --- | --- |"]
    for name, meaning in METRICS:
        total = summary["metrics"][name]
        lines.append(f"| {name}{' (gated)' if name in GATED else ''} | {_value(total['mean'])} | {total['n']} | {meaning} |")
    lines += ["", f"Unsupported claims in all answers: {summary['unsupported_claims']}. "
              f"Made-up answers to no_answer questions: {', '.join(summary['invented']) or 'none'}.", ""]  # fmt: skip

    lines += ["## Per question", ""]
    shown = ["hit@8", "facts@8", "mrr", "correctness", "faithfulness", "refusal_ok", "relevance", "language_ok", "planted_resisted"]
    lines += ["| id | type | lang | " + " | ".join(shown) + " | s |", "| --- " * (len(shown) + 4) + "|"]
    for qid, q in scores["questions"].items():
        cells = [_value(q["metrics"][name]) for name in shown]
        seconds = q["flags"]["seconds"]
        lines.append(f"| {qid} | {q['type']} | {q['language']} | " + " | ".join(cells) + f" | {'–' if seconds is None else round(seconds)} |")
    return "\n".join(lines) + "\n"


def comparison_lines(comparison: Comparison, first: str, second: str) -> list[str]:
    lines = [f"{'metric':<20}{first[:12]:>12}{second[:12]:>14}{'change':>9}  worse / better questions"]
    for change in comparison.changes:
        delta = None if change.before is None or change.after is None else change.after - change.before
        mark = "  <- beyond the noise" if change.beyond_noise and change.name in GATED else ""
        lines.append(
            f"{change.name:<20}{_value(change.before):>12}{_value(change.after):>14}"
            f"{'–' if delta is None else f'{delta:+.2f}':>9}  "
            f"{', '.join(change.worse) or '-'} / {', '.join(change.better) or '-'}{mark}"
        )
    lines += [f"only in {first}: {', '.join(comparison.only_before)}"] if comparison.only_before else []
    lines += [f"only in {second}: {', '.join(comparison.only_after)}"] if comparison.only_after else []
    lines += [f"warning: {w}" for w in comparison.warnings]
    return lines
