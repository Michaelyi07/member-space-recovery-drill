# Annual Recovery Drill Plan

Cadence per platform operations policy: at least 1 database recovery drill,
1 application rollback drill and 1 file recovery drill per quarter; 1 security
incident tabletop exercise every half year (Q2 and Q4). Role codes only —
no personal names: OPS (operations on-call), DBA (database administrator),
APP (application owner), SEC (security officer), BIZ (member-space business
owner), MGR (engineering manager, drill judge).

| Quarter | Drill item | Participating roles | Scenario | Pass criteria | Record archive |
|---|---|---|---|---|---|
| Q1 | Database recovery drill | DBA, OPS, MGR | Restore PostgreSQL 16 nightly backup into a scratch cluster after a simulated disk failure | Restore completes within RTO 4h; row counts and checksum spot-checks match the backup manifest | ops-wiki/drill-records/<year>/q1-db-restore.md |
| Q1 | Application rollback drill | APP, OPS, MGR | Roll back the FastAPI workbench to the previous release tag behind the load balancer | Rollback completes within RTO 30min; health probes 200 on all instances; no schema drift | ops-wiki/drill-records/<year>/q1-app-rollback.md |
| Q1 | File recovery drill (object storage) | OPS, APP, MGR | Run scripts/drill_object_restore.py: 20 objects deleted and restored from prior versions | Restore success rate 100%; restored sha256 equals the sha256 in attachment_records; report archived | ops-wiki/drill-records/<year>/q1-object-restore.md |
| Q2 | Database recovery drill | DBA, OPS, MGR | Point-in-time recovery to a timestamp 30 minutes before a simulated bad migration | PITR reaches the target timestamp; affected rows verified against the audit snapshot | ops-wiki/drill-records/<year>/q2-db-pitr.md |
| Q2 | Application rollback drill | APP, OPS, MGR | Roll back the member portal mini-program backend after a simulated failed deploy | Rollback within RTO 30min; queue:* backlog drained within 15min after recovery | ops-wiki/drill-records/<year>/q2-app-rollback.md |
| Q2 | File recovery drill (object storage) | OPS, APP, MGR | Lifecycle-window recovery: object deleted 29 days ago restored from its prior version | Restore success rate 100% inside the 30-day lifecycle window; out-of-window restore correctly FAILs | ops-wiki/drill-records/<year>/q2-object-restore.md |
| Q2 | Security incident tabletop (half-yearly) | SEC, OPS, DBA, APP, BIZ, MGR | Tabletop: attachment store credential leak with attempted bulk deletion | Timeline assembled within 60min; revocation, version-based recovery and member notice steps each have a named role and decision point | ops-wiki/drill-records/<year>/q2-security-tabletop.md |
| Q3 | Database recovery drill | DBA, OPS, MGR | Full cluster failover to the warm standby instance | Failover within RTO 1h; replication lag at cutover ≤ 30s | ops-wiki/drill-records/<year>/q3-db-failover.md |
| Q3 | Application rollback drill | APP, OPS, MGR | Roll back the AI-assisted tooling service after a simulated model-proxy regression | Rollback within RTO 30min; feature flags revert to safe defaults | ops-wiki/drill-records/<year>/q3-app-rollback.md |
| Q3 | File recovery drill (object storage) + persistence review | OPS, APP, MGR | Redis flush drill (scripts/drill_redis_flush.py) plus object restore on the same day | Redis core interfaces recovered within 5 minutes; object restore success rate 100%; persistence config review signed off | ops-wiki/drill-records/<year>/q3-redis-object-drill.md |
| Q4 | Database recovery drill | DBA, OPS, MGR | Restore from quarterly full backup into a clean environment before the year-end freeze | Restore within RTO 4h; backup retention policy verified (30-day window) | ops-wiki/drill-records/<year>/q4-db-restore.md |
| Q4 | Application rollback drill | APP, OPS, MGR | Roll back the management dashboard release during a simulated peak-week incident | Rollback within RTO 30min; dashboard metrics re-aligned with the database source | ops-wiki/drill-records/<year>/q4-app-rollback.md |
| Q4 | File recovery drill (object storage) | OPS, APP, MGR | Cross-category restore: one object per category (avatar, attachment, poster, knowledge) restored after simulated deletion | Restore success rate 100%; every category path recovered; report archived | ops-wiki/drill-records/<year>/q4-object-restore.md |
| Q4 | Security incident tabletop (half-yearly) | SEC, OPS, DBA, APP, BIZ, MGR | Tabletop: Redis persistence failure with session loss during a member event | Re-login flow verified for all session:* holders; recovery timeline within the 5-minute core-interface budget; postmortem owner named | ops-wiki/drill-records/<year>/q4-security-tabletop.md |

Archive location: all drill records are archived under
`ops-wiki/drill-records/<year>/` (platform operations wiki), one markdown
record per drill with the raw command outputs attached.
