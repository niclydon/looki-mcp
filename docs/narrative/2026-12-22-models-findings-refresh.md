# Models and parity findings refresh for Dec 2026 drift (OB-71681)

Discovery: the Dec 22, 2026 looki-mcp API parity run (RP-118) shipped
runtime fixes in OB-71677..OB-71680 (chat start_time, /events/latest,
journals flat mode, moments range mode), but the documentation layer
still described the Nov 2026 contract. models.py's header still stated
shapes re-verified 2026-11-09 and official_parity_api_findings.md was
the Nov 2026 record. Six drift items were left:

1. A new journal type MOMENT_TEXT appears live (legacy bucket scan of
   2026-12-21/22 and the flat-mode type set) but was absent from
   models.py. The observed flat-100 type set is 9 types:
   AUDIO_SUMMARY, COMIC_PAGE, DAILY_HEALTH_REPORT, DAILY_VLOG, DIARY,
   MANUAL_AUDIO_SUMMARY, MOMENT_TEXT, PLOG, YESTERDAY_RECAP.
2. Flat-mode journal entries carry keys {content, created_at, date,
   description, id, media_items, recorded_at, title, type, tz}, with
   no start_date/bucket fields. OB-71679 had already documented the
   flat shape in JournalEntryModel and JournalsFeedResponse; this OB
   adds the explicit sorted key set and clarifies that the model's
   start_date field is legacy/bucket only.
3. Platform docs list /summaries type as only daily | weekly | chat,
   but the live 422 enum error confirms moment is a fourth accepted
   value and type=moment returns items. models.py already knew this;
   the discrepancy is now recorded explicitly in both models.py and
   the findings doc.
4. Health-reports range wording: platform docs say end_date is
   capped at 29 days after start_date; a live 40-day request still
   silently returned the first 30 inclusive days
   (2026-11-12..2026-12-11). Both wordings are now recorded.
5. Doc hashes moved: platform api-reference HTML sha256 prefix
   c4e2d875d39c8838, cli 48e8955f9cb54e8c, looki-personal-memory skill
   4e7add06a36b8b8a (was 76718777b5d9). CLI is now 0.7.0 (2026-12-09)
   with config * and auth refresh commands; plugin 1.0.6 / skills
   1.1.0 (2026-12-11).
6. Operational note, not a defect: the latest health report date was
   2026-12-15 on 2026-12-22 (upstream generation lag).

The RP-119 downstream note on this OB adds the measured MOMENT_TEXT
shape: 121 entries in Nexus raw and silver, 2026-11-19 to 2026-12-21
(~3.7/day); no title, no media, no moment link; description averaging
63 chars; content present on 40% of entries. Downstream raw journal
vocabulary is 14 types (the upstream 9 plus WEEKLY_JOURNAL,
STORYBOARD, DIETARY, DAILY_ROUTINE, SYSTEM_POST).

Fix: documentation only, no runtime change.

- looki_mcp/models.py: a third-pass header paragraph dated
  2026-12-22, the JOURNAL_TYPES_OBSERVED_FLAT_2026_12_22 constant and
  MOMENT_TEXT notes on JournalEntryModel, the summaries discrepancy
  note on SummariesResponse, and the cap-wording plus generation-lag
  notes on HealthReportsResponse. Historical notes are kept; the
  2026-12-22 layer sits on top of them.
- official_parity_api_findings.md: a new Dec 2026 section appended
  after (not rewriting) the Nov 2026 record, covering the dual-mode
  journals/moments surface, /events/latest, chat start_time, the
  MOMENT_TEXT and summaries/health items above, and the new
  doc/skill hashes and upstream versions.
- scripts/api_contract_probe.py is deliberately not touched here:
  registering MOMENT_TEXT in its KNOWN_JOURNAL_TYPES copy is
  OB-71682.

Tests: scripts/test_tool_count.py passes and the full offline gate
(scripts/run_offline_tests.sh) passes; grep confirms MOMENT_TEXT in
models.py and the findings doc.
