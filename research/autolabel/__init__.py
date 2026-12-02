"""Local auto-labeller for N1/N2 (D-076): frozen proposals that a person reviews span by span.

The proposer runs on extractor v2 features on this machine only; no video leaves the computer.
Proposals for a speaker come from a model fitted without that speaker. Every proposed span reaches the
experiment only through a complete human review (`promptpres-auto-review-v1`, tier AUTO_REVIEWED).
"""
