"""The engine's version stamp (DC-20, R-F2).

The single source for the engine's release version. Releases are git
tags (R-I3) and installers pin the workflow's engine ref (R-F2, Q-D) —
this stamp is what those pins name; the tag-agreement check lands with
DC-22's engine CI. It is deliberately NOT the bundle-contract version
(``engine/ingest.py``'s ``MANIFEST_SCHEMA_VERSION`` versions the
refresh manifest): conflating the two would couple release cadence to
the export contract.
"""

ENGINE_VERSION = "0.1.0"
