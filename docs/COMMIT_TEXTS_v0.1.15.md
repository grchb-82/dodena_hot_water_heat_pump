# Suggested Git commit messages — v0.1.15

For a single upload through GitHub:

```text
release: DODENA Hot Water Heat Pump v0.1.15

Fix cooling calibration eligibility and stale notification replies.
Capture per-field sensor context and expose calibration diagnostics.
Add independent heating and cooling request intervals and device navigation.
Improve calibration charts, dashboard export and regression coverage.
```

For logically grouped commits:

```text
fix(calibration): guard draw-free probe intervals and reject unstable endpoints
```

```text
fix(notifications): reject replies from expired cooling sessions and compressor pauses
```

```text
feat(calibration): capture per-field context and expose learning eligibility
```

```text
feat(notifications): configure independent phase intervals and device deep links
```

```text
feat(charts): add session-relative cooling view and active curve error
```

```text
test: cover calibration continuity, persistence, routing and malformed inputs
```

```text
docs(release): publish v0.1.15 release notes and installation guidance
```
