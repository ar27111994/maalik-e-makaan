-- A row 20261212171459_restrict_reminder_templates.sql must refuse to run on:
-- a reminder logged under a template the app cannot read ('overdue_gentle',
-- as the local seed wrote it). Seeded on a database migrated up to
-- 20261112092618_residence.sql; applying the migration must then fail with
-- the "-- expect:" line in its error and leave the database exactly as it was.
-- The row with the app's 'overdue' is not counted.
--
-- expect: reminder templates: stored reminders use a template the app cannot read; nothing was changed
-- expect: Rows per template: overdue_gentle: 1.
select set_config('app.today_override', '2026-12-12', true);

insert into auth.users (id, email, email_confirmed_at) values
  ('00000000-0000-4000-8000-0000000c0031', 'refused-reminders@example.com', now());
insert into public.portfolios (id, name, created_by) values
  ('00000000-0000-4000-8000-0000000d0031', 'Refused reminders', '00000000-0000-4000-8000-0000000c0031');
insert into public.portfolio_members (portfolio_id, user_id, role) values
  ('00000000-0000-4000-8000-0000000d0031', '00000000-0000-4000-8000-0000000c0031', 'owner');
insert into public.properties (id, portfolio_id, name, city, province) values
  ('00000000-0000-4000-8000-0000000e0031', '00000000-0000-4000-8000-0000000d0031', 'House X', 'Karachi', 'sindh');
insert into public.units (id, portfolio_id, property_id, label) values
  ('00000000-0000-4000-8000-0000000e0032', '00000000-0000-4000-8000-0000000d0031',
   '00000000-0000-4000-8000-0000000e0031', 'Flat 1');
insert into public.tenants (id, portfolio_id, full_name) values
  ('00000000-0000-4000-8000-0000000e0033', '00000000-0000-4000-8000-0000000d0031', 'Tenant X');
insert into public.leases (id, portfolio_id, unit_id, tenant_id, start_date, billing_starts_on, monthly_rent)
values
  ('00000000-0000-4000-8000-0000000e0034', '00000000-0000-4000-8000-0000000d0031',
   '00000000-0000-4000-8000-0000000e0032', '00000000-0000-4000-8000-0000000e0033',
   '2026-12-01', '2026-12-01', 1000);

insert into public.reminder_logs (portfolio_id, lease_id, channel, template, language) values
  ('00000000-0000-4000-8000-0000000d0031', '00000000-0000-4000-8000-0000000e0034',
   'whatsapp', 'overdue', 'roman_ur'),
  ('00000000-0000-4000-8000-0000000d0031', '00000000-0000-4000-8000-0000000e0034',
   'whatsapp', 'overdue_gentle', 'roman_ur');
