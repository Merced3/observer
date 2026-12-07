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
from observer.config import ObserverConfig
from observer.models import (
    IngestResult,
    Observation,
    build_dedupe_key,
    compute_content_hash,
    compute_observation_id,
)
from observer.poller import ObservationPoller, PollResult, build_harness
from observer.store import ObservationStore

__all__ = [
    "AdapterError",
    "GreenhouseCareerAdapter",
    "IngestResult",
    "Observation",
    "ObservationPoller",
    "ObservationStore",
    "ObserverConfig",
    "PollResult",
    "SourceAdapter",
    "SourceConfig",
    "SourceRegistry",
    "TransientAdapterError",
    "build_default_registry",
    "build_harness",
    "build_dedupe_key",
    "compute_content_hash",
    "compute_observation_id",
    "load_sources_config",
]
