# Agent-compatible preactivation only

This supersedes the v122 signing target. Keep both drafts unpublished.
The stock agent rejects inherited image labels. Original source and revision
must still match the two original labels and the locked v122 inputs.
The staging tool compares every config field except those labels, every
layer digest, and all catalog entry fields except image IDs, size and archive
digest. The agent, trust root, public release, Pages and defaults stay unchanged.

Use the existing manual isolated workflow once on reviewed main, for only
the reviewed draft ID and lock digest. Do not retry a partial stage.
The candidate lacks retained archives and agents. Do not activate it.
