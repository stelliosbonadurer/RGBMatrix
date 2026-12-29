# Ownership and data flow

Before: Network Watcher and Cellular Automata each create a scanner and write
history for the duration of their own run. The phone reads the active child's
runtime snapshot.

After:

```text
controller lifetime
  one network worker -> tracker/history -> global HTTP snapshot -> phone page
                           |
                           +-> atomic runtime snapshot -> optional panel reader
                                                          (one visualization)
```

Scanning and naming run off request and render threads. The existing privileged
network helper still manages connectivity, with no device discovery added there.
The FFT runtime has no changes, locks, allocations, or reads for this feature.

Only the worker writes device history. Panel consumers baseline their first
snapshot so enabling presentation does not replay old arrivals. Stale snapshots
must visibly stop claiming that discovery is current.

Rejected: one scanner inside every program (gaps and duplicate ownership), a new
root scanning daemon (unnecessary privileges/lifecycle), and injecting generic
overlays into the FFT path (outside the requested quiet background behavior).
