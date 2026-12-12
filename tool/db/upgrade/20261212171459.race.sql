-- A write that races 20261212171459_restrict_reminder_templates.sql: run in
-- another session on the rows of 20261212171459.before.sql, left uncommitted
-- while the migration starts, and committed once the migration waits for its
-- lock. The old CHECK accepts the template and the new one refuses it, so the
-- migration must count it and refuse to run, not commit a NOT VALID CHECK
-- that the next migration then fails to validate (tool/db/upgrade_test.sh,
-- "race check").
--
-- expect: reminder templates: stored reminders use a template the app cannot read; nothing was changed
-- expect: Rows per template: overdue_gentle: 1.
insert into public.reminder_logs (portfolio_id, lease_id, channel, template, language) values
  ('00000000-0000-4000-8000-0000000d0021', '00000000-0000-4000-8000-0000000e0024',
   'whatsapp', 'overdue_gentle', 'ur');
