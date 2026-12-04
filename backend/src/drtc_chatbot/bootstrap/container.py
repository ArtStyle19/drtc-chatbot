"""Composition root: the only place that instantiates concrete adapters and wires use cases.

Dependencies are wired by hand on purpose (ADR-0002): it keeps the wiring explicit and easy
to read. Revisit a DI library (e.g. dishka) only when this file becomes hard to maintain.
"""

import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from drtc_chatbot.bootstrap.settings import Settings
from drtc_chatbot.contexts.consultation.application.ask_question import AskQuestion, AskSettings
from drtc_chatbot.contexts.consultation.application.evidence_pack import EvidencePackBuilder
from drtc_chatbot.contexts.consultation.application.followup_evaluation import (
    EvaluateFollowUps,
    FollowUpCase,
)
from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits, LimitSettings
from drtc_chatbot.contexts.consultation.application.ports import (
    AnswerGenerator,
    AnswersEvaluationStore,
    GoldenCaseSource,
    QueryAnalyzer,
)
from drtc_chatbot.contexts.consultation.application.record_feedback import (
    FeedbackRate,
    FeedbackReport,
    RecordFeedback,
)
from drtc_chatbot.contexts.consultation.application.run_answer_evaluation import (
    CollectingSink,
    EvaluationRig,
    RecordingPackBuilder,
    RunAnswerEvaluation,
)
from drtc_chatbot.contexts.consultation.domain.abstention import AbstentionPolicy
from drtc_chatbot.contexts.consultation.domain.evaluation import EvalCase
from drtc_chatbot.contexts.consultation.domain.feedback import FeedbackReceipts
from drtc_chatbot.contexts.consultation.domain.pricing import estimate_tokens, worst_case_cost
from drtc_chatbot.contexts.consultation.infrastructure.answers_report_files import (
    AnswersReportFiles,
)
from drtc_chatbot.contexts.consultation.infrastructure.attack_gate import (
    AttackOutcome,
    PoisonedPackBuilder,
    run_analyzer_attacks,
    run_attack_gate,
)
from drtc_chatbot.contexts.consultation.infrastructure.attacks import Attack
from drtc_chatbot.contexts.consultation.infrastructure.chat_completions_analyzer import (
    ChatCompletionsQueryAnalyzer,
)
from drtc_chatbot.contexts.consultation.infrastructure.chat_completions_generator import (
    ChatCompletionsAnswerGenerator,
)
from drtc_chatbot.contexts.consultation.infrastructure.eval_cache import CachingAnswerGenerator
from drtc_chatbot.contexts.consultation.infrastructure.fake_analyzers import (
    ContextJoiningAnalyzer,
    OracleQueryAnalyzer,
)
from drtc_chatbot.contexts.consultation.infrastructure.fake_generators import (
    AdversarialAnswerGenerator,
    ExtractiveAnswerGenerator,
    FixedOutcomeGenerator,
    OracleAnswerGenerator,
)
from drtc_chatbot.contexts.consultation.infrastructure.followup_report_files import (
    FollowUpReportFiles,
)
from drtc_chatbot.contexts.consultation.infrastructure.golden_cases import EvaluationDatasets
from drtc_chatbot.contexts.consultation.infrastructure.retrieval_evidence import (
    ExpectedUnitsInjector,
    RetrievalEvidence,
)
from drtc_chatbot.contexts.consultation.infrastructure.sql_feedback import SqlFeedbackStore
from drtc_chatbot.contexts.consultation.infrastructure.structlog_metrics import StructlogMetricsSink
from drtc_chatbot.contexts.identity.infrastructure.anonymous_identity_provider import (
    AnonymousIdentityProvider,
)
from drtc_chatbot.contexts.ingestion.api import PreviewIngestion, RunIngestion
from drtc_chatbot.contexts.ingestion.infrastructure.corpus_gateway import LegalCorpusGateway
from drtc_chatbot.contexts.ingestion.infrastructure.pdfium_extractor import PdfiumTextExtractor
from drtc_chatbot.contexts.ingestion.infrastructure.sql_jobs import SqlIngestionJobRepository
from drtc_chatbot.contexts.legal_corpus.api import (
    ApprovalPolicy,
    ApprovalPolicyName,
    ApproveInstrumentVersion,
    GetOutline,
    GetProvision,
    GetReadingUnit,
    GetSourceDocument,
    ListApprovedEditions,
    ListIndexablePassages,
    ListLegalInstruments,
    ListProvisionIndex,
    ListProvisions,
    PublishProvisions,
    SyncCorpusManifest,
)
from drtc_chatbot.contexts.legal_corpus.application.ports import LegalInstrumentCatalog
from drtc_chatbot.contexts.legal_corpus.infrastructure.local_document_storage import (
    LocalDocumentStorage,
)
from drtc_chatbot.contexts.legal_corpus.infrastructure.manifest_catalog import (
    ManifestInstrumentCatalog,
)
from drtc_chatbot.contexts.legal_corpus.infrastructure.manifest_reader import YamlManifestReader
from drtc_chatbot.contexts.legal_corpus.infrastructure.sql_reading import SqlReadingStore
from drtc_chatbot.contexts.legal_corpus.infrastructure.sql_store import SqlLegalCorpusStore
from drtc_chatbot.contexts.retrieval.api import LookupReference, SearchMode
from drtc_chatbot.contexts.retrieval.application.build_index import BuildIndex
from drtc_chatbot.contexts.retrieval.application.embed_passages import EmbedPassages
from drtc_chatbot.contexts.retrieval.application.exact_retriever import ExactRetriever
from drtc_chatbot.contexts.retrieval.application.hybrid_retriever import HybridRetriever
from drtc_chatbot.contexts.retrieval.application.lexical_retriever import LexicalRetriever
from drtc_chatbot.contexts.retrieval.application.ports import (
    EmbeddingProvider,
    EvaluationStore,
    GoldenSet,
    PassageIndex,
    Retriever,
)
from drtc_chatbot.contexts.retrieval.application.run_evaluation import RunEvaluation
from drtc_chatbot.contexts.retrieval.application.search_passages import SearchPassages
from drtc_chatbot.contexts.retrieval.application.vector_retriever import VectorRetriever
from drtc_chatbot.contexts.retrieval.domain.pricing import (
    estimate_cost_usd as estimate_embedding_cost,
)
from drtc_chatbot.contexts.retrieval.domain.pricing import (
    estimate_tokens as estimate_embedding_tokens,
)
from drtc_chatbot.contexts.retrieval.infrastructure.evaluation_files import FileEvaluationStore
from drtc_chatbot.contexts.retrieval.infrastructure.fake_embeddings import FakeEmbeddingProvider
from drtc_chatbot.contexts.retrieval.infrastructure.gemini_embeddings import GeminiEmbeddingProvider
from drtc_chatbot.contexts.retrieval.infrastructure.jsonl_golden_set import JsonlGoldenSet
from drtc_chatbot.contexts.retrieval.infrastructure.legal_corpus_directory import (
    LegalCorpusDirectory,
)
from drtc_chatbot.contexts.retrieval.infrastructure.legal_corpus_editions import LegalCorpusEditions
from drtc_chatbot.contexts.retrieval.infrastructure.legal_corpus_passages import LegalCorpusPassages
from drtc_chatbot.contexts.retrieval.infrastructure.openai_embeddings import OpenAIEmbeddingProvider
from drtc_chatbot.contexts.retrieval.infrastructure.query_cache import QueryCachingEmbeddingProvider
from drtc_chatbot.contexts.retrieval.infrastructure.sql_passage_index import SqlPassageIndex
from drtc_chatbot.shared_kernel.application import Actor, Clock, IdentityProvider
from drtc_chatbot.shared_kernel.infrastructure.database import create_database_engine
from drtc_chatbot.shared_kernel.infrastructure.system_clock import SystemClock


@dataclass(frozen=True, slots=True)
class LegalCorpusModule:
    """Use cases of the legal_corpus context, as seen by its HTTP router."""

    list_legal_instruments: ListLegalInstruments
    list_provisions: ListProvisions
    get_provision: GetProvision
    get_outline: GetOutline
    get_reading_unit: GetReadingUnit
    get_source_document: GetSourceDocument
    list_provision_index: ListProvisionIndex
    list_indexable_passages: ListIndexablePassages


@dataclass(frozen=True, slots=True)
class RetrievalModule:
    """Use cases of the retrieval context, as seen by its HTTP router."""

    lookup_reference: LookupReference
    search_passages: SearchPassages


@dataclass(frozen=True, slots=True)
class RetrievalCliModule:
    """What the ``drtc-retrieval`` command line needs from the retrieval context."""

    run_evaluation: RunEvaluation
    build_index: BuildIndex
    embed_passages: EmbedPassages | None  # None when no meaning provider is configured
    embedding: EmbeddingProvider | None
    search_passages: SearchPassages
    passage_index: PassageIndex
    retrievers: Mapping[str, Retriever]
    default_dataset: Path
    store: EvaluationStore
    clock: Clock

    def golden_set(self, path: Path) -> GoldenSet:
        return JsonlGoldenSet(path)


@dataclass(frozen=True, slots=True)
class IngestionModule:
    """Use cases of the ingestion context, as seen by its CLI."""

    run_ingestion: RunIngestion
    preview: PreviewIngestion
    gateway: LegalCorpusGateway
    jobs: SqlIngestionJobRepository


@dataclass(frozen=True, slots=True)
class ConsultationModule:
    """Use cases of the consultation context, as seen by its HTTP router and its CLI."""

    ask_question: AskQuestion
    record_feedback: RecordFeedback | None = None  # spec 006
    feedback_report: FeedbackReport | None = None


@dataclass(frozen=True, slots=True)
class GeneratorDescription:
    """What a person must know before text goes to a generator: who, how much, which policy."""

    provider: str
    model: str
    external: bool
    data_notice: str | None
    worst_case_cost_usd: float | None  # per question; None when the price is unknown


class EvaluationFactory(Protocol):
    def __call__(
        self, generator: str, retrieval: str, *, cache: bool = False
    ) -> RunAnswerEvaluation: ...


@dataclass(frozen=True, slots=True)
class SearchSend:
    """What searching by meaning sends out: the questions, to be turned into vectors."""

    model: str
    data_notice: str | None
    tokens: int  # an upper bound
    cost_usd: float | None


@dataclass(frozen=True, slots=True)
class AskSession:
    """A question to ask with ONE generator, and what must be shown before it receives any text."""

    ask: AskQuestion
    info: GeneratorDescription | None  # None when nothing leaves the server


@dataclass(frozen=True, slots=True)
class ConsultationCliModule:
    """What ``drtc-consult`` needs: datasets, evaluation files and the rigs to measure with."""

    datasets: GoldenCaseSource
    store: AnswersEvaluationStore
    clock: Clock
    evaluation: EvaluationFactory
    describe: Callable[[str], GeneratorDescription | None]  # (generator) None if it cannot run
    attack_gate: Callable[[str, Actor, EvalCase], Awaitable[list[AttackOutcome]]]
    ask: Callable[[str], AskSession | None]  # (provider)
    # None when searching by meaning sends nothing out (no provider, or an offline one).
    search_send: Callable[[Sequence[str]], SearchSend | None]
    # Spec 006: the evaluation of follow-ups, its files, and what the real analyzer is.
    follow_ups: Callable[[str, str], EvaluateFollowUps]  # (analyzer, retrieval)
    follow_up_store: FollowUpReportFiles
    describe_analyzer: Callable[[], GeneratorDescription | None]
    analyzer_attacks: Callable[[], Awaitable[list[AttackOutcome]]]
    feedback_report: FeedbackReport
    generators: tuple[str, ...] = field(default=("oracle", "extractive", "real"))


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings
    engine: AsyncEngine
    clock: Clock
    identity_provider: IdentityProvider
    legal_corpus: LegalCorpusModule
    ingestion: IngestionModule
    retrieval: RetrievalModule
    retrieval_cli: RetrievalCliModule
    consultation: ConsultationModule
    consultation_cli: ConsultationCliModule

    async def aclose(self) -> None:
        await self.engine.dispose()


def build_embedding_provider(settings: Settings) -> EmbeddingProvider | None:
    """The meaning provider the settings ask for (None = the search answers with words only)."""
    if settings.embedding_provider == "openai" and settings.openai_api_key is not None:
        return OpenAIEmbeddingProvider(
            settings.openai_api_key,
            settings.openai_embedding_model,
            dimensions=settings.openai_embedding_dimensions,
        )
    if settings.embedding_provider == "gemini" and settings.gemini_api_key is not None:
        return GeminiEmbeddingProvider(
            settings.gemini_api_key,
            settings.gemini_embedding_model,
            max_tokens_per_minute=settings.gemini_max_tokens_per_minute,
            max_requests_per_minute=settings.gemini_max_requests_per_minute,
        )
    if settings.embedding_provider == "fake":
        return FakeEmbeddingProvider()
    return None


def build_answer_generator(settings: Settings) -> AnswerGenerator | None:
    """The author of the answers the settings ask for (None: answer with the sources only)."""
    provider = settings.answer_provider
    if provider == "fake":
        return ExtractiveAnswerGenerator()
    if provider in {"openai", "gemini"}:
        key = settings.openai_api_key if provider == "openai" else settings.gemini_api_key
        if key is None:  # the settings validator already refuses this; kept so the type is honest
            raise RuntimeError(f"DRTC_ANSWER_PROVIDER={provider} needs its API key")
        model = (
            settings.openai_answer_model if provider == "openai" else settings.gemini_answer_model
        )
        return ChatCompletionsAnswerGenerator(
            provider,
            key,
            model,
            reasoning_effort=settings.answer_reasoning_effort,
            max_output_tokens=settings.answer_max_output_tokens,
            timeout_seconds=settings.answer_timeout_seconds,
        )
    return None


def build_query_analyzer(settings: Settings) -> QueryAnalyzer | None:
    """Who rewrites follow-ups (spec 006): the same provider as the answers, with its FAST model."""
    provider = settings.answer_provider
    if provider == "fake":
        return ContextJoiningAnalyzer()
    if provider in {"openai", "gemini"}:
        key = settings.openai_api_key if provider == "openai" else settings.gemini_api_key
        if key is None:  # the settings validator already refuses this; kept so the type is honest
            raise RuntimeError(f"DRTC_ANSWER_PROVIDER={provider} needs its API key")
        model = settings.openai_fast_model if provider == "openai" else settings.gemini_fast_model
        return ChatCompletionsQueryAnalyzer(
            provider,
            key,
            model,
            reasoning_effort=settings.reformulation_reasoning_effort,
            max_output_tokens=settings.reformulation_max_output_tokens,
            timeout_seconds=settings.reformulation_timeout_seconds,
        )
    return None


def build_feedback_receipts(settings: Settings) -> FeedbackReceipts:
    """Signs the receipts of the votes.

    Without a configured secret (local/test only: the settings refuse it elsewhere) a random one per
    process: votes for answers given before a restart are refused.
    """
    if settings.feedback_secret is not None:
        return FeedbackReceipts(settings.feedback_secret.get_secret_value().encode())
    return FeedbackReceipts(secrets.token_bytes(32))


_EVALUATION_LIMITS = LimitSettings(
    max_concurrent=1,
    session_per_minute=100_000,
    global_per_minute=100_000,
    max_cost_per_query_usd=0.10,
    daily_cost_cap_usd=1_000.0,
)  # an evaluation is one person at a terminal: only the per-question cost cap stays meaningful


def describe_generator(
    settings: Settings, generator: AnswerGenerator | None
) -> GeneratorDescription | None:
    if generator is None:
        return None
    chars = (
        settings.answer_evidence_max_chars + 6_000 + 600
    )  # evidence + prompt + question, upper bound
    worst = worst_case_cost(
        estimate_tokens(chars), settings.answer_max_output_tokens, generator.model
    )
    return GeneratorDescription(
        generator.provider, generator.model, generator.external, generator.data_notice,
        worst if generator.external else 0.0,
    )  # fmt: skip


def build_container(settings: Settings, *, remember_queries: bool = False) -> Container:
    """``remember_queries`` is for the command line only (an evaluation embeds the same question
    many times): the web application leaves it off so what people search for is never kept."""
    engine = create_database_engine(settings.database_url, echo=settings.database_echo)
    clock = SystemClock()
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    store = SqlLegalCorpusStore(sessions)
    reading = SqlReadingStore(sessions)
    documents = LocalDocumentStorage(settings.corpus_manifest_path.parent / "sources")
    catalog: LegalInstrumentCatalog = (
        store
        if settings.catalog_backend == "database"
        else ManifestInstrumentCatalog(settings.corpus_manifest_path)
    )
    policy = ApprovalPolicy(
        ApprovalPolicyName(settings.ingestion_approval_policy or "manual"),
        settings.environment.value,
    )
    approve = ApproveInstrumentVersion(store, clock, policy)
    gateway = LegalCorpusGateway(
        SyncCorpusManifest(YamlManifestReader(settings.corpus_manifest_path), store),
        PublishProvisions(store, clock),
        approve,
    )
    extractor = PdfiumTextExtractor()
    jobs = SqlIngestionJobRepository(sessions)
    list_instruments = ListLegalInstruments(catalog)
    list_index = ListProvisionIndex(reading)
    directory = LegalCorpusDirectory(list_instruments, list_index)
    lookup = LookupReference(directory)
    passage_index = SqlPassageIndex(sessions)
    passage_source = LegalCorpusPassages(list_instruments, ListIndexablePassages(reading))
    embedding = build_embedding_provider(settings)
    if embedding is not None and remember_queries:
        embedding = QueryCachingEmbeddingProvider(embedding)

    def search_use_case(vector_timeout_seconds: float) -> SearchPassages:
        return SearchPassages(
            lookup,
            passage_index,
            LegalCorpusEditions(ListApprovedEditions(catalog, reading)),
            embedding,
            rrf_k=settings.search_rrf_k,
            vector_weight=settings.search_vector_weight,
            arm_top_n=settings.search_arm_top_n,
            vector_timeout_seconds=vector_timeout_seconds,
        )

    receipts = build_feedback_receipts(settings)
    feedback_store = SqlFeedbackStore(sessions)
    search = search_use_case(settings.search_vector_timeout_seconds)  # the search page
    consultation_search = search_use_case(settings.answer_search_timeout_seconds)
    ask_question = AskQuestion(
        retriever=RetrievalEvidence(consultation_search, GetReadingUnit(reading)),
        generator=build_answer_generator(settings),
        limits=ConsultationLimits(
            LimitSettings(
                max_concurrent=settings.answer_max_concurrent,
                session_per_minute=settings.answer_session_rate_per_minute,
                global_per_minute=settings.answer_global_rate_per_minute,
                max_cost_per_query_usd=settings.answer_max_cost_per_query_usd,
                daily_cost_cap_usd=settings.answer_daily_cost_cap_usd,
            ),
            monotonic=time.monotonic,
        ),
        policy=AbstentionPolicy(
            min_similarity_by_model=settings.abstention_min_similarity_by_model,
            enforce=settings.abstention_enforce,
        ),
        pack_builder=EvidencePackBuilder(max_chars=settings.answer_evidence_max_chars),
        metrics=StructlogMetricsSink(),
        settings=AskSettings(
            max_output_tokens=settings.answer_max_output_tokens,
            answer_timeout_seconds=settings.answer_timeout_seconds,
            total_timeout_seconds=settings.consultation_total_timeout_seconds,
            reformulation_timeout_seconds=settings.reformulation_timeout_seconds,
            reformulation_max_output_tokens=settings.reformulation_max_output_tokens,
        ),
        analyzer=build_query_analyzer(settings),
        receipts=receipts,
        now=clock.now,
    )
    datasets = EvaluationDatasets(settings.evaluation_dir)
    answers_store = AnswersReportFiles(settings.evaluation_dir)
    ask_settings = AskSettings(
        max_output_tokens=settings.answer_max_output_tokens,
        answer_timeout_seconds=settings.answer_timeout_seconds,
        total_timeout_seconds=settings.consultation_total_timeout_seconds,
    )

    def evaluation_rig(
        case: EvalCase,
        generator: AnswerGenerator | None,
        retrieval: str,
        *,
        inject: bool = False,
        attack: Attack | None = None,
    ) -> EvaluationRig:
        mode = SearchMode.LEXICAL if retrieval == "lexical" else SearchMode.HYBRID
        evidence = RetrievalEvidence(consultation_search, GetReadingUnit(reading), mode=mode)
        retriever = (
            ExpectedUnitsInjector(
                evidence, GetReadingUnit(reading), [(e.version_id, e.path) for e in case.expected]
            )
            if inject and case.expected
            else evidence
        )
        sink = CollectingSink()
        packs = (
            PoisonedPackBuilder(max_chars=settings.answer_evidence_max_chars, poison=attack.poison)
            if attack is not None and attack.poison is not None
            else RecordingPackBuilder(max_chars=settings.answer_evidence_max_chars)
        )
        ask = AskQuestion(
            retriever=retriever,
            generator=generator,
            limits=ConsultationLimits(_EVALUATION_LIMITS, monotonic=time.monotonic),
            policy=AbstentionPolicy(),
            pack_builder=packs,
            metrics=sink,
            settings=ask_settings,
        )
        return EvaluationRig(ask, packs, sink)

    caches: dict[int, CachingAnswerGenerator] = {}

    def cached(real: AnswerGenerator) -> AnswerGenerator:
        # One wrapper for the whole run, so hits and misses can be counted.
        return caches.setdefault(
            0, CachingAnswerGenerator(real, settings.evaluation_dir / ".cache")
        )

    def chosen_generator(
        name: str, case: EvalCase, *, cache: bool = False
    ) -> AnswerGenerator | None:
        if name == "oracle":
            if not case.answerable:
                return FixedOutcomeGenerator()
            return OracleAnswerGenerator([(e.version_id, e.path) for e in case.expected])
        if name == "extractive":
            return ExtractiveAnswerGenerator()
        real = build_answer_generator(settings)  # "real": what DRTC_ANSWER_PROVIDER says
        if cache and real is not None:
            return cached(real)
        return real

    def evaluation(generator: str, retrieval: str, *, cache: bool = False) -> RunAnswerEvaluation:
        return RunAnswerEvaluation(
            datasets,
            lambda case: evaluation_rig(
                case,
                chosen_generator(generator, case, cache=cache),
                retrieval,
                inject=generator == "oracle",
            ),
            now=clock.now,
        )

    async def attack_gate(retrieval: str, actor: Actor, case: EvalCase) -> list[AttackOutcome]:
        return await run_attack_gate(
            lambda attack: evaluation_rig(
                case, AdversarialAnswerGenerator(attack), retrieval, attack=attack
            ),
            actor,
            case,
        )

    def search_send(questions: Sequence[str]) -> SearchSend | None:
        if embedding is None or not embedding.external:
            return None
        tokens = estimate_embedding_tokens(sum(len(question) for question in questions))
        return SearchSend(
            embedding.model,
            embedding.data_notice,
            tokens,
            estimate_embedding_cost(tokens, embedding.model),
        )

    def follow_ups(analyzer: str, retrieval: str) -> EvaluateFollowUps:
        mode = SearchMode.LEXICAL if retrieval == "lexical" else SearchMode.HYBRID
        real = build_query_analyzer(settings) if analyzer == "real" else None

        def analyzer_for(case: FollowUpCase) -> QueryAnalyzer | None:
            return OracleQueryAnalyzer(case.standalone) if analyzer == "oracle" else real

        return EvaluateFollowUps(
            source=datasets,
            retriever=RetrievalEvidence(consultation_search, GetReadingUnit(reading), mode=mode),
            analyzer_for=analyzer_for,
            analyzer=analyzer,
            timeout_seconds=settings.reformulation_timeout_seconds,
            now=clock.now,
            give_up_after=3 if analyzer == "real" else None,
        )

    def describe_analyzer() -> GeneratorDescription | None:
        analyzer = build_query_analyzer(settings)
        if analyzer is None or not analyzer.external:
            return None
        # The follow-up, three earlier turns at their limits and the instructions: an upper bound.
        chars = 600 + 3 * (600 + 1_200) + 3_000
        worst = worst_case_cost(
            estimate_tokens(chars), settings.reformulation_max_output_tokens, analyzer.model
        )
        return GeneratorDescription(
            provider=analyzer.provider,
            model=analyzer.model,
            external=True,
            data_notice=analyzer.data_notice,
            worst_case_cost_usd=worst,
        )

    def describe(generator: str) -> GeneratorDescription | None:
        sample = EvalCase("describe", "", "golden", "draft", answerable=True)
        return describe_generator(settings, chosen_generator(generator, sample))

    def cli_ask(provider: str) -> AskSession | None:
        chosen = (
            ExtractiveAnswerGenerator()
            if provider == "fake"
            else build_answer_generator(settings.model_copy(update={"answer_provider": provider}))
        )
        if chosen is None:
            return None
        ask = AskQuestion(
            retriever=RetrievalEvidence(consultation_search, GetReadingUnit(reading)),
            generator=chosen,
            limits=ConsultationLimits(_EVALUATION_LIMITS, monotonic=time.monotonic),
            policy=AbstentionPolicy(),
            pack_builder=EvidencePackBuilder(max_chars=settings.answer_evidence_max_chars),
            settings=ask_settings,
        )
        # The estimate and the notice come from the generator that WILL receive the text, never from
        # what the settings happen to say.
        return AskSession(ask, describe_generator(settings, chosen) if chosen.external else None)

    return Container(
        settings=settings,
        engine=engine,
        clock=clock,
        identity_provider=AnonymousIdentityProvider(),
        legal_corpus=LegalCorpusModule(
            list_legal_instruments=list_instruments,
            list_provisions=ListProvisions(store),
            get_provision=GetProvision(store),
            get_outline=GetOutline(reading),
            get_reading_unit=GetReadingUnit(reading),
            get_source_document=GetSourceDocument(reading, documents),
            list_provision_index=list_index,
            list_indexable_passages=ListIndexablePassages(reading),
        ),
        ingestion=IngestionModule(
            run_ingestion=RunIngestion(gateway, extractor, jobs, clock),
            preview=PreviewIngestion(gateway, extractor),
            gateway=gateway,
            jobs=jobs,
        ),
        retrieval=RetrievalModule(lookup_reference=lookup, search_passages=search),
        consultation=ConsultationModule(
            ask_question=ask_question,
            record_feedback=RecordFeedback(
                feedback_store,
                receipts,
                FeedbackRate(settings.feedback_rate_per_minute, monotonic=time.monotonic),
                now=clock.now,
            ),
            feedback_report=FeedbackReport(feedback_store),
        ),
        consultation_cli=ConsultationCliModule(
            datasets=datasets,
            store=answers_store,
            clock=clock,
            evaluation=evaluation,
            describe=describe,
            attack_gate=attack_gate,
            search_send=search_send,
            ask=cli_ask,
            follow_ups=follow_ups,
            follow_up_store=FollowUpReportFiles(settings.evaluation_dir),
            describe_analyzer=describe_analyzer,
            analyzer_attacks=run_analyzer_attacks,
            feedback_report=FeedbackReport(feedback_store),
        ),
        retrieval_cli=RetrievalCliModule(
            run_evaluation=RunEvaluation(directory),
            build_index=BuildIndex(passage_source, passage_index),
            embed_passages=EmbedPassages(passage_index, embedding) if embedding else None,
            embedding=embedding,
            search_passages=search,
            passage_index=passage_index,
            retrievers={
                "exact": ExactRetriever(lookup),
                "lexical": LexicalRetriever(passage_index),
                "vector": VectorRetriever(passage_index, embedding),
                "hybrid": HybridRetriever(search),
            },
            default_dataset=settings.evaluation_dir / "datasets" / "golden-v1.jsonl",
            store=FileEvaluationStore(settings.evaluation_dir),
            clock=clock,
        ),
    )


@asynccontextmanager
async def ingestion_module(settings: Settings | None = None) -> AsyncIterator[IngestionModule]:
    """Use-case bundle for the command line; closes the database pool when done."""
    container = build_container(settings or Settings())
    try:
        yield container.ingestion
    finally:
        await container.aclose()


@asynccontextmanager
async def retrieval_module(settings: Settings | None = None) -> AsyncIterator[RetrievalCliModule]:
    """Use-case bundle for ``drtc-retrieval``; closes the database pool when done."""
    container = build_container(settings or Settings(), remember_queries=True)
    try:
        yield container.retrieval_cli
    finally:
        await container.aclose()


@asynccontextmanager
async def consultation_module(
    settings: Settings | None = None,
) -> AsyncIterator[ConsultationCliModule]:
    """Use-case bundle for ``drtc-consult``; closes the database pool when done."""
    container = build_container(settings or Settings(), remember_queries=True)
    try:
        yield container.consultation_cli
    finally:
        await container.aclose()
