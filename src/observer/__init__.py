"""Observer: source-neutral sensory and ingestion layer."""

from observer.adapters import (
    AdapterError,
    GreenhouseCareerAdapter,
    SourceAdapter,
    SourceConfig,
    SourceRegistry,
    TransientAdapterError,
    build_default_registry,
    load_sources_config,
)
from observer.api import create_app
from observer.config import ObserverConfig
from observer.models import (
    IngestResult,
    Observation,
    ObservationPage,
    SequencedObservation,
    SourceHealth,
    build_dedupe_key,
    compute_content_hash,
    compute_observation_id,
)
from observer.poller import (
    ObservationPoller,
    PollResult,
    build_harness,
    build_status_snapshot,
)
from observer.store import ObservationStore

__all__ = [
    "AdapterError",
    "GreenhouseCareerAdapter",
    "IngestResult",
    "Observation",
    "ObservationPage",
    "ObservationPoller",
    "ObservationStore",
    "ObserverConfig",
    "PollResult",
    "SequencedObservation",
    "SourceAdapter",
    "SourceConfig",
    "SourceHealth",
    "SourceRegistry",
    "TransientAdapterError",
    "build_default_registry",
    "build_harness",
    "build_status_snapshot",
    "build_dedupe_key",
    "compute_content_hash",
    "compute_observation_id",
    "create_app",
    "load_sources_config",
]
