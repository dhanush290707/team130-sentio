# Sentio — Project Specification

## 1. Overview

**Sentio** is an AI-powered **Early Warning System** for student wellbeing, built for the ServiceNow Co-Innovation Day competition (**Track 02 — Early Warning System**).

- **Target User:** University Student Wellbeing Coordinator
- **Core Objective:** Spot students who may need help before crisis by unifying fragmented signals, detecting anomalies and risk patterns early, generating explainable insights, and triggering coordinated ServiceNow workflows.

## 2. Architecture

Sentio uses a clean, monolithic full-stack architecture designed for rapid parallel development by three developers:

- **Frontend (React + Vite):** Single-page dashboard for the University Student Wellbeing Coordinator, using Recharts for visualizations and Lucide Icons. Communicates exclusively with the FastAPI backend over REST APIs.
- **Backend (Python + FastAPI + PostgreSQL):** Monolithic API server handling persistence, orchestration, and REST endpoints. Invokes AI/ML, NLP, RAG, and ServiceNow integration modules via direct Python function calls (no separate microservices).
- **AI/ML & Integrations:**
  - **ML:** Scikit-learn & Isolation Forest (with Pandas/NumPy) for anomaly detection and early-warning risk scoring.
  - **NLP:** Hugging Face Transformers for processing text signals.
  - **RAG & LLM:** FAISS vector index + NVIDIA NIM-hosted Nemotron (`nvidia/nemotron-3.5-lightning-30b-a3b`) for retrieving relevant university support policies and generating coordinator-ready summaries.
  - **Workflow Automation:** ServiceNow REST APIs and Flow Designer (with mock mode support for local development).

## 3. Deployment & Environment

- **Dependency Management:** Pipenv (Python 3.13)
- **Target Deployment:** Render
- **Configuration:** Environment variables managed via `.env` (see `.env.example` for required keys).

## 4. Scope Status

This document is initialized as a shared baseline. Detailed API schemas (`docs/API_CONTRACT.md`) and internal module interfaces (`docs/MODULE_CONTRACT.md`) will be finalized collaboratively by the team before implementation begins.
