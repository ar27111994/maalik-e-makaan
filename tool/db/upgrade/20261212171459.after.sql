-- 20261212171459_restrict_reminder_templates.sql kept every reminder the app
-- logged (see 20261212171459.before.sql), and now refuses a template the app
-- cannot read.
do $$
declare
  v_got text[];
begin
  select array_agg(template order by template) into v_got
  from public.reminder_logs
  where lease_id = '00000000-0000-4000-8000-0000000e0024';
  if v_got is distinct from array['due_today', 'overdue', 'payment_received', 'upcoming', 'utility_bill'] then
    raise exception 'upgrade 20261212171459: the reminders are %', v_got;
  end if;
  begin
    insert into public.reminder_logs (portfolio_id, lease_id, channel, template, language)
    values ('00000000-0000-4000-8000-0000000d0021', '00000000-0000-4000-8000-0000000e0024',
            'whatsapp', 'overdue_gentle', 'en');
    raise exception 'upgrade 20261212171459: a template the app cannot read was logged';
  exception when check_violation then
    null;
  end;
end
$$;
