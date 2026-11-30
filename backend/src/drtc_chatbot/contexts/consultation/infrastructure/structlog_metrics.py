"""MetricsSink adapter: one structured log event per consultation, numbers and codes only."""

import structlog

from drtc_chatbot.contexts.consultation.application.metrics import ConsultationMetrics

logger = structlog.get_logger("drtc_chatbot.consultation")


class StructlogMetricsSink:
    def record(self, metrics: ConsultationMetrics) -> None:
        logger.info("consultation", **metrics.as_fields())
