-- ============================================================================
-- Validates the reminder template CHECK that
-- 20261212171459_restrict_reminder_templates.sql replaced NOT VALID. This file
-- is its own transaction under supabase db push, so VALIDATE holds SHARE
-- UPDATE EXCLUSIVE on reminder_logs while it scans: reads and writes go on.
--
-- The previous migration refused to run while a stored reminder had another
-- template, and every write since its commit has met the CHECK, so this scan
-- finds nothing to refuse. If it fails anyway, nothing here is applied and the
-- CHECK stays NOT VALID (still enforced on every new write); the query in the
-- previous migration's header lists the rows.
-- ============================================================================

set local lock_timeout = '5s';
set local statement_timeout = '60s';

alter table public.reminder_logs validate constraint reminder_logs_template_check;
