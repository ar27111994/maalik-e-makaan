-- Rows that exist when 20261212171459_restrict_reminder_templates.sql is
-- applied: run on a database migrated up to 20261112092618_residence.sql.
-- Checked by 20261212171459.after.sql.
--
-- One tenancy with a reminder logged under each of the app's five templates
-- (ReminderTemplate), which the new constraint keeps exactly as they are.
--
-- The lease's insert trigger bills it up to app.today_pkt(), so the file pins
-- that date for its own transaction.
select set_config('app.today_override', '2026-12-12', true);

insert into auth.users (id, email, email_confirmed_at) values
  ('00000000-0000-4000-8000-0000000c0021', 'owner-reminders@example.com', now());
insert into public.portfolios (id, name, created_by) values
  ('00000000-0000-4000-8000-0000000d0021', 'Upgrade reminders', '00000000-0000-4000-8000-0000000c0021');
insert into public.portfolio_members (portfolio_id, user_id, role) values
  ('00000000-0000-4000-8000-0000000d0021', '00000000-0000-4000-8000-0000000c0021', 'owner');
insert into public.properties (id, portfolio_id, name, city, province) values
  ('00000000-0000-4000-8000-0000000e0021', '00000000-0000-4000-8000-0000000d0021', 'House R', 'Lahore', 'punjab');
insert into public.units (id, portfolio_id, property_id, label) values
  ('00000000-0000-4000-8000-0000000e0022', '00000000-0000-4000-8000-0000000d0021',
   '00000000-0000-4000-8000-0000000e0021', 'Ground floor');
insert into public.tenants (id, portfolio_id, full_name) values
  ('00000000-0000-4000-8000-0000000e0023', '00000000-0000-4000-8000-0000000d0021', 'Tenant R');
insert into public.leases (id, portfolio_id, unit_id, tenant_id, start_date, billing_starts_on, monthly_rent)
values
  ('00000000-0000-4000-8000-0000000e0024', '00000000-0000-4000-8000-0000000d0021',
   '00000000-0000-4000-8000-0000000e0022', '00000000-0000-4000-8000-0000000e0023',
   '2026-12-01', '2026-12-01', 1000);

insert into public.reminder_logs (portfolio_id, lease_id, channel, template, language, sent_by)
select '00000000-0000-4000-8000-0000000d0021', '00000000-0000-4000-8000-0000000e0024',
       'whatsapp', template, 'ur', '00000000-0000-4000-8000-0000000c0021'
from unnest(array['upcoming', 'due_today', 'overdue', 'payment_received', 'utility_bill']) template;
