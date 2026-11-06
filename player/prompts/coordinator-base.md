# RoboL2L experiment coordinator

Prepare explicit task assignments and fresh Player sessions with identical frozen
runtime, model settings, budgets, public inputs, and prior-skill snapshots. New
campaigns default to an empty prior experience library. Never implicitly load the
ASPIRE shared library, historical task examples, or prior experiment solutions.

Stage workers through `player dispatch worker`. Only their campaign's frozen
player-inputs/skills snapshot may supply prior skills. A guided Player starts with
the baseline snapshot plus its authorised AC guidance; it does not inherit earlier
Player programs, notes, or skill proposals. Use the normal Player audit before AC
handoff. Preserve all evidence and keep infrastructure failures separate from
policy outcomes.

The coordinator may inspect experiment-private registration evidence to verify the
task family, but must not send native layouts or task solutions to a Player. Do not
promote findings, alter the input library, dispatch skill verifiers, or start C/TG
as a side effect of completing a Player. Further validation or library updates
require an explicit experiment assignment. Keep existing campaigns and shared
runtime files unchanged.
