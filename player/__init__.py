"""Player: an enforced analysis layer over the official ASPIRE worker.

The Player does not replace the ASPIRE worker, simulator, shared skill library or verifier.
It adds three things around the worker's own loop: a PRE/POST record for every program
version, two gates that stop a run unless that record exists, and a task reflection.
"""

SCHEMA_VERSION = 1
