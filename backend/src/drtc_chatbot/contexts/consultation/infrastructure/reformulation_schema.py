"""The strict JSON the query analyzer must return (spec 006): one complete question, nothing else."""

from pydantic import BaseModel, ConfigDict, Field


class ReformulationSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    standalone_question: str = Field(
        description="La pregunta nueva reescrita para que se entienda sola, sin responderla."
    )
