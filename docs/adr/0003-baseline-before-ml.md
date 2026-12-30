# ADR 0003: Transparent recommendation baseline before ML

- Status: Accepted
- Decision: Use skill-token overlap, issue labels and a small comment penalty until a labelled dataset exists.
- Context: There are no hand-labelled profile/issue pairs or held-out metrics yet.
- Consequences: Ranking reasons are explainable and deterministic. Do not describe it as machine learning or claim model performance. A LightGBM ranker must beat repository-held-out baselines before adoption.
