"""Small builders for the evidence of the consultation tests (texts as the real norms write them)."""

from drtc_chatbot.contexts.consultation.domain.evidence import (
    EvidenceItem,
    EvidencePack,
    Verification,
)

RENAT_70 = (
    "La habilitación de un vehículo para prestar servicio de transporte se cancela por el "
    "incumplimiento de las condiciones técnicas, o a solicitud del transportista."
)
TUO_218_2 = (
    "El término para la interposición de los recursos es de quince (15) días perentorios, y deberá "
    "resolverse en el plazo de treinta (30) días."
)
LEY_2_E = (
    "Servicio de transporte público de personas: es aquel que se presta a cambio de una contraprestación "
    "económica, con una multa de 0,5 UIT por incumplimiento."
)


def item(
    number: int,
    text: str,
    *,
    citation: str,
    instrument_id: str = "ds-017-2009-mtc",
    path: str = "articulo:70",
    status: Verification = Verification.UNVERIFIED,
    matched: bool = True,
    warnings: tuple[str, ...] = (),
) -> EvidenceItem:
    return EvidenceItem(
        id=f"E{number}",
        instrument_id=instrument_id,
        instrument_short_name=instrument_id.upper(),
        version_id=f"{instrument_id}@2021",
        edition_label="Edición de prueba",
        verification_status=status,
        path=path,
        unit_path=path.split("/", maxsplit=1)[0],
        kind="article",
        label=path.rsplit(":", maxsplit=1)[-1],
        text=text,
        page_start=41,
        page_end=41,
        citation=citation,
        citation_formal=f"{citation}. Edición de prueba (edición no verificada).",
        review_warnings=warnings,
        matched=matched,
    )


def make_items(status: Verification = Verification.UNVERIFIED) -> tuple[EvidenceItem, ...]:
    return (
        item(
            1,
            RENAT_70,
            citation="D.S. N.° 017-2009-MTC, art. 70",
            path="articulo:70",
            status=status,
        ),
        item(
            2,
            TUO_218_2,
            citation="TUO de la Ley N.° 27444, art. 218, num. 218.2",
            instrument_id="tuo-ley-27444",
            path="articulo:218/numeral:218.2",
            status=status,
        ),
        item(
            3,
            LEY_2_E,
            citation="Ley N.° 27181, art. 2, lit. e)",
            instrument_id="ley-27181",
            path="articulo:2/literal:e",
            status=status,
        ),
    )


def make_pack(status: Verification = Verification.UNVERIFIED, **kwargs: object) -> EvidencePack:
    return EvidencePack.create(make_items(status), **kwargs)  # type: ignore[arg-type]
