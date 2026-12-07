"""Detection package exports."""

from riskweave.detection.engine import DetectionEngine, DetectionRepos
from riskweave.detection.evidence import WeightedEvidence, compute_evidence_weight
from riskweave.detection.features import FeatureResult, compute_features
from riskweave.detection.gates import evaluate_gates
from riskweave.detection.novel import NovelDiscovery
from riskweave.detection.scenario_match import load_scenario_library, match_scenario_signature
from riskweave.detection.scoring import score, sigmoid
from riskweave.detection.state_machine import StateMachineContext, StateMachineOutput, transition_state
from riskweave.detection.uncertainty import compute_uncertainty

__all__ = [
    "DetectionEngine",
    "DetectionRepos",
    "FeatureResult",
    "NovelDiscovery",
    "StateMachineContext",
    "StateMachineOutput",
    "WeightedEvidence",
    "compute_evidence_weight",
    "compute_features",
    "compute_uncertainty",
    "evaluate_gates",
    "load_scenario_library",
    "match_scenario_signature",
    "score",
    "sigmoid",
    "transition_state",
]
