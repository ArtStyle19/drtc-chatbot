"""Loads the versioned prompt and renders the messages: the question and the passages as delimited DATA.

A passage is escaped so that it cannot close its own delimiter (a text with ``</evidencia>`` in it would otherwise
be read as an instruction). Only ``<`` and ``>`` are escaped: legal texts hold ``&`` and quotation marks, and
changing them would make a faithful quote look altered to the validator.
"""

import hashlib
from pathlib import Path

from drtc_chatbot.contexts.consultation.domain.evidence import EvidencePack

PROMPT_VERSION = "answer.v1"
_PROMPT_FILE = Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md"


def _data(text: str) -> str:
    return text.replace("<", "&lt;").replace(">", "&gt;")


def _attribute(text: str) -> str:
    return _data(text).replace('"', "&quot;")


def system_prompt() -> str:
    return _PROMPT_FILE.read_text(encoding="utf-8")


def prompt_hash() -> str:
    """A fingerprint of the exact prompt text: a change of wording changes it, so a run can be reproduced."""
    return hashlib.sha256(system_prompt().encode("utf-8")).hexdigest()[:16]


def render_user_message(question: str, pack: EvidencePack) -> str:
    parts = [f"<pregunta>{_data(question)}</pregunta>", ""]
    for item in pack.items:
        pages = (
            str(item.page_start)
            if item.page_start == item.page_end
            else f"{item.page_start}-{item.page_end}"
        )
        parts.append(
            f'<evidencia id="{item.id}" norma="{_attribute(item.instrument_short_name)}" '
            f'pagina="{pages}">{_data(item.text)}</evidencia>'
        )
    return "\n".join(parts)
