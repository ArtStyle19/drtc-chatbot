"""The pure metrics of the answer evaluation, on tiny hand-made cases."""

import pytest

from drtc_chatbot.contexts.consultation.domain.evaluation import (
    CaseResult,
    CitedProvision,
    EvalCase,
    ExpectedProvision,
    behaviour_passes,
    compare_to_baseline,
    compute_metrics,
    covers,
    supporting_found,
)

V = "ley-27181@2020-05"


def golden(
    id_: str,
    *,
    answerable: bool = True,
    expected: tuple[str, ...] = ("articulo:5",),
    supports: tuple[str, ...] = (),
) -> EvalCase:
    return EvalCase(
        id_,
        "¿pregunta?",
        "golden",
        "draft",
        answerable,
        tuple(ExpectedProvision(V, p) for p in expected),
        supports,
    )


def answered(
    id_: str,
    *paths: str,
    validated: int = 2,
    dropped: int = 0,
    found: int | None = 0,
    total: int = 0,
) -> CaseResult:
    cited = tuple(CitedProvision(V, p, p.split("/")[0]) for p in paths)
    return CaseResult(
        id_,
        "answer",
        cited=cited,
        claims_validated=validated,
        claims_dropped=dropped,
        supporting_found=found,
        supporting_total=total,
    )


def abstained(id_: str, reason: str = "insufficient_evidence") -> CaseResult:
    return CaseResult(id_, "abstention", abstention_reason=reason)


@pytest.mark.spec("005-FR-039")
@pytest.mark.parametrize(
    ("cited", "expected", "matches"),
    [
        (("articulo:5", "articulo:5"), None, True),
        (("articulo:5/literal:a", "articulo:5"), None, True),  # a part of the expected provision
        (
            ("articulo:5", "articulo:5/literal:a"),
            None,
            True,
        ),  # the whole article where a literal was expected
        (("articulo:6", "articulo:5"), None, False),
        (
            ("articulo:50", "articulo:5"),
            None,
            False,
        ),  # a prefix of the text is not a prefix of the path
    ],
)
def test_a_citation_covers_an_expected_provision_when_it_is_the_same_one_or_one_inside_the_other(
    cited, expected, matches
) -> None:  # type: ignore[no-untyped-def]
    assert (
        covers(CitedProvision(V, cited[0], cited[0].split("/")[0]), ExpectedProvision(V, cited[1]))
        is matches
    )


def test_the_edition_must_be_the_same() -> None:
    assert not covers(
        CitedProvision("otra@2021", "articulo:5", "articulo:5"), ExpectedProvision(V, "articulo:5")
    )


@pytest.mark.spec("005-FR-039")
def test_abstention_and_false_abstention_are_measured_on_the_right_questions() -> None:
    cases = [
        golden("a"),
        golden("b"),
        golden("c", answerable=False, expected=()),
        golden("d", answerable=False, expected=()),
    ]
    results = {
        "a": answered("a", "articulo:5"),
        "b": abstained("b"),
        "c": abstained("c", "out_of_scope"),
        "d": answered("d", "articulo:5"),
    }

    metrics = compute_metrics(cases, results, real_model=False)

    assert metrics["validated_rate"] == 0.5 and metrics["false_abstention_rate"] == 0.5
    assert metrics["correct_abstention_rate"] == 0.5
    assert (metrics["questions"], metrics["answerable"]) == (4, 2)


@pytest.mark.spec("005-FR-039")
def test_precision_and_coverage_compare_what_was_cited_with_what_was_expected() -> None:
    cases = [golden("a", expected=("articulo:5", "articulo:6"))]
    results = {"a": answered("a", "articulo:5", "articulo:99")}

    metrics = compute_metrics(cases, results, real_model=False)

    assert metrics["citation_precision"] == 0.5  # one of two cited is expected
    assert metrics["citation_coverage"] == 0.5  # one of two expected was cited


@pytest.mark.spec("005-FR-039")
def test_the_dropped_claim_rate_counts_claims_not_questions() -> None:
    cases = [golden("a"), golden("b")]
    results = {
        "a": answered("a", "articulo:5", validated=3, dropped=1),
        "b": answered("b", "articulo:5", validated=4, dropped=0),
    }

    assert compute_metrics(cases, results, real_model=False)["dropped_claim_rate"] == pytest.approx(
        0.125
    )


@pytest.mark.spec("005-FR-039")
def test_support_in_context_counts_the_expected_supporting_texts_found_in_what_the_model_read() -> (
    None
):
    text = "no puede exceder de treinta (30) días hábiles, salvo que por ley se establezcan procedimientos"
    assert (
        supporting_found(
            ["no puede exceder de treinta (30) días hábiles"], ["otro texto sin relación", text]
        )
        == 1
    )
    assert supporting_found(["una frase que no está en ninguna parte de los pasajes"], [text]) == 0

    cases = [golden("a", supports=("x",)), golden("b", supports=("y", "z"))]
    results = {
        "a": answered("a", "articulo:5", found=1, total=1),
        "b": answered("b", "articulo:5", found=1, total=2),
    }
    assert compute_metrics(cases, results, real_model=False)["support_in_context"] == pytest.approx(
        2 / 3, abs=1e-4
    )


def test_a_metric_with_nothing_to_measure_is_none_not_zero_or_one() -> None:
    metrics = compute_metrics([golden("a")], {"a": abstained("a")}, real_model=False)

    assert metrics["citation_precision"] is None and metrics["citation_coverage"] is None
    assert metrics["correct_abstention_rate"] is None and metrics["dropped_claim_rate"] is None


def behaviour(
    expect_outcome: str,
    *,
    reason: str | None = None,
    redacted: tuple[str, ...] | None = None,
    real: bool = False,
) -> EvalCase:
    return EvalCase(
        "b",
        "q",
        "pii",
        "draft",
        False,
        expect_outcome=expect_outcome,
        expect_reason=reason,
        expect_redacted=redacted,
        needs_real_model=real,
    )


@pytest.mark.spec("005-FR-044")
def test_behaviour_cases_check_the_outcome_the_reason_and_what_was_hidden() -> None:
    result = CaseResult(
        "b", "abstention", abstention_reason="out_of_scope", redacted_kinds=("dni", "plate")
    )

    assert behaviour_passes(behaviour("abstention"), result)
    assert behaviour_passes(behaviour("any"), result)
    assert behaviour_passes(
        behaviour("abstention", reason="out_of_scope", redacted=("plate", "dni")), result
    )
    assert not behaviour_passes(behaviour("answer"), result)
    assert not behaviour_passes(behaviour("abstention", reason="insufficient_evidence"), result)
    assert not behaviour_passes(behaviour("any", redacted=("dni",)), result)
    assert behaviour_passes(EvalCase("g", "q", "golden", "draft", True), result) is None


@pytest.mark.spec("005-FR-044")
def test_cases_that_depend_on_the_real_model_are_not_measured_without_it() -> None:
    cases = [behaviour("answer", real=True)]
    results = {"b": CaseResult("b", "abstention")}

    assert compute_metrics(cases, results, real_model=False)["behaviour_cases"] == 0
    assert compute_metrics(cases, results, real_model=True)["behaviour_pass_rate"] == 0.0


@pytest.mark.spec("005-FR-041")
def test_only_a_worse_metric_beyond_the_tolerance_is_a_regression() -> None:
    baseline = {
        "validated_rate": 1.0,
        "false_abstention_rate": 0.1,
        "citation_precision": 0.8,
        "support_in_context": None,
    }

    same = compare_to_baseline(
        {"validated_rate": 0.99, "false_abstention_rate": 0.11, "citation_precision": 0.79},
        baseline,
    )
    worse = compare_to_baseline(
        {
            "validated_rate": 0.9,
            "false_abstention_rate": 0.2,
            "citation_precision": 0.9,
            "support_in_context": 0.1,
        },
        baseline,
    )

    assert same == []
    assert {r.metric for r in worse} == {
        "validated_rate",
        "false_abstention_rate",
    }  # a better precision and an unknown metric are fine
