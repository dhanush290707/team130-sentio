"""Synthetic data and knowledge base package for Sentio."""

from backend.data.demo_scenarios import get_demo_scenario, list_demo_scenarios
from backend.data.synthetic_generator import generate_synthetic_dataset

__all__ = [
    "generate_synthetic_dataset",
    "get_demo_scenario",
    "list_demo_scenarios",
]
