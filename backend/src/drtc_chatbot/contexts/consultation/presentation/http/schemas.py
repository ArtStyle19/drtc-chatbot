"""HTTP models of the consultation (the public API contract, in Spanish)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from drtc_chatbot.contexts.consultation.application.dto import (
    AbstentionEvent,
    AnswerEvent,
    ConsultationEvent,
    ConsultationResult,
    ErrorEvent,
    SourcesEvent,
    SourceView,
    StageEvent,
)
from drtc_chatbot.contexts.consultation.domain.answer import (
    Abstention,
    Section,
    ValidatedAnswer,
    ValidatedClaim,
)

Role = Literal["support", "related"]
VerificationStatus = Literal[
    "verified_current", "unverified", "pending_review", "superseded", "repealed", "unknown"
]
ClaimKindOut = Literal["rule", "interpretation", "recommendation"]
AbstentionReasonOut = Literal[
    "out_of_scope",
    "insufficient_evidence",
    "unsupported_claims",
    "search_degraded",
    "provider_failed",
]
RedactionKindOut = Literal["dni", "ruc", "phone", "email", "plate"]


class ConsultationIn(BaseModel):
    # The domain decides 1-600 characters (code question_invalid, no echo); this only bounds what is parsed.
    question: str = Field(
        max_length=20_000,
        description="La pregunta, de 1 a 600 caracteres. Viaja en el cuerpo, nunca en la dirección.",
    )


class RedactionOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: RedactionKindOut
    count: int


class SourceOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(description="E1, E2…: identificador de esta consulta; la persona ve la cita.")
    citation: str = Field(description="Cita redactada por el servidor.")
    citation_formal: str = Field(
        description="Cita para pegar en un documento: incluye la edición y su estado de verificación."
    )
    instrument_id: str
    instrument_short_name: str
    version_id: str
    edition_label: str
    verification_status: VerificationStatus
    may_be_presented_as_current: bool
    path: str
    unit_path: str
    page_start: int
    page_end: int
    review_warnings: list[str]
    role: Role = Field(description="support respalda la respuesta; related solo se halló.")

    @classmethod
    def from_view(cls, view: SourceView) -> SourceOut:
        return cls(
            id=view.id,
            citation=view.citation,
            citation_formal=view.citation_formal,
            instrument_id=view.instrument_id,
            instrument_short_name=view.instrument_short_name,
            version_id=view.version_id,
            edition_label=view.edition_label,
            verification_status=view.verification_status.value,
            may_be_presented_as_current=view.may_be_presented_as_current,
            path=view.path,
            unit_path=view.unit_path,
            page_start=view.page_start,
            page_end=view.page_end,
            review_warnings=list(view.review_warnings),
            role=view.role.value,
        )


class ClaimCitationOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str
    quote: str | None = Field(description="Frase literal ya validada contra el pasaje.")


class ClaimOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    kind: ClaimKindOut
    citations: list[ClaimCitationOut]

    @classmethod
    def from_claim(cls, claim: ValidatedClaim) -> ClaimOut:
        return cls(
            text=claim.text,
            kind=claim.kind.value,
            citations=[
                ClaimCitationOut(source_id=c.evidence_id, quote=c.quote) for c in claim.citations
            ],
        )


class SectionsOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    conclusion: list[ClaimOut]
    legal_basis: list[ClaimOut]
    analysis: list[ClaimOut]
    exceptions_and_limits: list[ClaimOut]


class EvidenceStateOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    cited: int
    verified_current: int
    unverified: int


class AnswerOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    sections: SectionsOut
    omitted_claims: int = Field(
        description="Afirmaciones que no se pudieron respaldar y se omitieron."
    )
    validity_statement: str = Field(description="Frase de vigencia redactada por el servidor.")
    evidence_state: EvidenceStateOut
    disclaimer: str

    @classmethod
    def from_answer(cls, answer: ValidatedAnswer) -> AnswerOut:
        def section(which: Section) -> list[ClaimOut]:
            return [ClaimOut.from_claim(c) for c in answer.sections.get(which, ())]

        return cls(
            sections=SectionsOut(
                conclusion=section(Section.CONCLUSION),
                legal_basis=section(Section.LEGAL_BASIS),
                analysis=section(Section.ANALYSIS),
                exceptions_and_limits=section(Section.EXCEPTIONS_AND_LIMITS),
            ),
            omitted_claims=answer.omitted_claims,
            validity_statement=answer.validity_statement,
            evidence_state=EvidenceStateOut(
                cited=answer.evidence_state.cited,
                verified_current=answer.evidence_state.verified_current,
                unverified=answer.evidence_state.unverified,
            ),
            disclaimer=answer.disclaimer,
        )


class AbstentionOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    reason: AbstentionReasonOut
    message: str
    missing_information: str | None

    @classmethod
    def from_abstention(cls, abstention: Abstention) -> AbstentionOut:
        return cls(
            reason=abstention.reason.value,
            message=abstention.message,
            missing_information=abstention.missing_information,
        )


class GeneratorOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    provider: str
    model: str
    demo: bool = Field(description="Verdadero solo para el generador de demostración (sin IA).")


class ConsultationOut(BaseModel):
    """Final result of a consultation: a validated answer or an abstention (never an error)."""

    model_config = ConfigDict(frozen=True)

    outcome: Literal["answer", "abstention"]
    request_id: str | None
    redactions: list[RedactionOut]
    sources: list[SourceOut]
    answer: AnswerOut | None
    abstention: AbstentionOut | None
    generator: GeneratorOut

    @classmethod
    def from_result(cls, result: ConsultationResult, request_id: str | None) -> ConsultationOut:
        return cls(
            outcome=result.outcome,
            request_id=request_id,
            redactions=[RedactionOut(kind=r.kind.value, count=r.count) for r in result.redactions],
            sources=[SourceOut.from_view(s) for s in result.sources],
            answer=AnswerOut.from_answer(result.answer) if result.answer else None,
            abstention=(
                AbstentionOut.from_abstention(result.abstention) if result.abstention else None
            ),
            generator=GeneratorOut(
                provider=result.generator.provider,
                model=result.generator.model,
                demo=result.generator.demo,
            ),
        )


# ---------------------------------------------------------------------------------------- stream events
# Each event is one JSON line of ``data:`` with a ``type`` discriminator and NO ``event:`` field: in SSE the
# named events lose their data type in the OpenAPI document and in the generated client (research R17).
class StageEventOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: Literal["stage"] = "stage"
    stage: Literal["redacting", "searching", "reading", "drafting", "validating"]


class SourcesEventOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: Literal["sources"] = "sources"
    sources: list[SourceOut]
    redactions: list[RedactionOut]


class AnswerEventOut(ConsultationOut):
    """The final result, identical to the body of POST /consultations (FR-038), plus its ``type``."""

    type: Literal["answer"] = "answer"


class AbstentionEventOut(ConsultationOut):
    type: Literal["abstention"] = "abstention"


class ErrorEventOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: Literal["error"] = "error"
    code: str
    message: str


ConsultationEventOut = Annotated[
    StageEventOut | SourcesEventOut | AnswerEventOut | AbstentionEventOut | ErrorEventOut,
    Field(discriminator="type"),
]


def to_event_out(
    event: ConsultationEvent, request_id: str | None
) -> StageEventOut | SourcesEventOut | AnswerEventOut | AbstentionEventOut | ErrorEventOut:
    if isinstance(event, StageEvent):
        return StageEventOut(stage=event.stage.value)
    if isinstance(event, SourcesEvent):
        return SourcesEventOut(
            sources=[SourceOut.from_view(s) for s in event.sources],
            redactions=[RedactionOut(kind=r.kind.value, count=r.count) for r in event.redactions],
        )
    if isinstance(event, AnswerEvent):
        return AnswerEventOut(**ConsultationOut.from_result(event.result, request_id).model_dump())
    if isinstance(event, AbstentionEvent):
        return AbstentionEventOut(
            **ConsultationOut.from_result(event.result, request_id).model_dump()
        )
    assert isinstance(event, ErrorEvent)  # noqa: S101 - the five event kinds
    return ErrorEventOut(code=event.code, message=event.message)
