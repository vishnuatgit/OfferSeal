from offerseal import engine
from offerseal.report import CheckResult, Document, Report, Severity, Status, proof_line, warning_line


def test_empty_registry_gives_a_valid_report():
    report = engine.run(Document(text="hello"), registry={})
    assert isinstance(report, Report)
    assert report.checks == []
    assert report.proof.kind == "not_signed"
    assert report.warnings.kind == "short"  # one word is too little to say "no warning signs"
    text = "We are pleased to offer you the role of analyst at our Pune office from June."
    long = engine.run(Document(text=text), registry={})
    assert long.warnings.kind == "none" and "does not prove" in long.warnings.text
    assert engine.run(Document(text=""), registry={}).warnings.kind == "not_checked"
    Report.model_validate_json(report.model_dump_json())


def _c(status, severity=None):
    return CheckResult(id="x", title="x", status=status, severity=severity)


def test_proof_line():
    assert proof_line(None, None).kind == "not_signed"
    assert proof_line(_c(Status.PASSED), "example.com").text == "Signed by example.com"
    assert proof_line(_c(Status.WARNING, Severity.SERIOUS), "example.com").text == "Signature does not match"
    assert proof_line(_c(Status.UNVERIFIED), "example.com").text == "Could not verify"


def test_warning_line():
    assert warning_line([_c(Status.WARNING, Severity.CAUTION)]).kind == "caution"
    assert warning_line([_c(Status.WARNING, Severity.CAUTION), _c(Status.WARNING, Severity.SERIOUS)]).kind == "serious"
    assert warning_line([_c(Status.PASSED), _c(Status.UNVERIFIED)]).kind == "none"


def test_every_check_runs_and_is_ordered():
    report = engine.run(Document(text="We are pleased to offer you the role."))
    assert [c.id for c in report.checks] == [n for n in engine.ORDER if n != "college_list"]
    with_college = engine.run(Document(text="We are pleased to offer you the role.", college_domain="c.example"))
    assert [c.id for c in with_college.checks] == engine.ORDER  # the college check only when a college was given


def test_empty_text_marks_text_checks_not_applicable():
    report = engine.run(Document(text=""))
    assert all(c.status == Status.NOT_APPLICABLE for c in report.checks)


def test_spec_example_parses():
    from pathlib import Path

    from offerseal.proof.company import parse_file

    example = Path(__file__).parents[1] / "docs/examples/hiring.json"
    file = parse_file(example.read_bytes())
    assert file.never_charges_candidates and file.key("2025-06").status == "retired"
    assert len(file.key("2026-12").public_key().public_bytes_raw()) == 32
