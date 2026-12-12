-- ============================================================================
-- A reminder's template is one the app can read.
--
-- reminder_logs.template was checked only against a pattern ('^[a-z_]{1,40}$'),
-- while the app reads it with a strict parser (ReminderTemplate in
-- app/lib/src/features/reminders/data/reminder.dart). One row with any other
-- name made a tenancy's whole list of reminders fail to load ("The reminders
-- could not be loaded"): the local seed logged 'overdue_gentle', and the
-- ledger of that tenancy could not show its reminders. The column now takes
-- exactly the app's five templates, as its sibling `language` takes exactly
-- the app's three languages. A new template changes this CHECK and
-- ReminderTemplate in the same pull request.
--
-- The app writes only these values, and the hosted project's rows were all
-- 'overdue' when this was written (a read-only count on 12 December 2026).
-- Should a row with another template exist when this runs, it refuses and
-- changes nothing; this query lists them:
--
--   select id, lease_id, template from public.reminder_logs
--   where template not in ('upcoming', 'due_today', 'overdue', 'payment_received', 'utility_bill');
--
-- A reminder is a record of what was sent, so no migration rewrites one: the
-- owner decides what such a row should say. The CHECK is added NOT VALID
-- here and validated by 20261212171500_restrict_reminder_templates_validate.sql
-- in its own transaction, as 20261108200216_identity_checks.sql does.
-- ============================================================================

-- An explicit transaction: LOCK TABLE needs a transaction block, and the
-- Supabase CLI sends a file as one implicit transaction, which is not a block
-- (20261108200216_identity_checks.sql, docs/uat.md D1). So this one does not
-- nest.
-- squawk-ignore transaction-nesting
begin;

set local lock_timeout = '5s';
set local statement_timeout = '60s';

-- The count must see every write that commits before the CHECK changes: one
-- committed between an unlocked count and the ALTER would pass the old CHECK,
-- escape the count and the NOT VALID ADD (which does not scan), and leave the
-- next migration's VALIDATE to fail. SHARE ROW EXCLUSIVE waits for open
-- writes and blocks new ones until this commits; reads go on.
-- (tool/db/upgrade/20261212171459.race.sql checks this.)
lock table public.reminder_logs in share row exclusive mode;

do $$
declare
  v_report text;
begin
  select string_agg(format('%s: %s', template, n), ', ' order by template)
  into v_report
  from (
    select template, count(*) as n
    from public.reminder_logs
    where template not in ('upcoming', 'due_today', 'overdue', 'payment_received', 'utility_bill')
    group by template
  ) t;

  if v_report is not null then
    raise exception 'reminder templates: stored reminders use a template the app cannot read; nothing was changed'
      using errcode = 'check_violation',
            detail = 'Rows per template: ' || v_report || '.',
            hint = 'Decide with the owner what each of these reminders should say, then apply this '
                   'migration again. The query is in its header.';
  end if;
end
$$;

-- The old CHECK is dropped in the statement that adds its replacement under
-- the same name, and every value the new CHECK accepts the old one accepted
-- too, so no client loses a guarantee.
alter table public.reminder_logs
  -- squawk-ignore ban-drop-constraint
  drop constraint reminder_logs_template_check,
  add constraint reminder_logs_template_check
    check (template in ('upcoming', 'due_today', 'overdue', 'payment_received', 'utility_bill')) not valid;

-- Closes the begin; above.
-- squawk-ignore transaction-nesting
commit;
