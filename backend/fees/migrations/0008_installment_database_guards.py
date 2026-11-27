from django.db import migrations


FORWARD_SQL = """
CREATE FUNCTION fees_guard_installment() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    assignment_status text;
    assignment_total numeric;
    scheduled_total numeric;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Installments are append-only and cannot be changed or deleted.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'installment_immutable';
    END IF;

    SELECT status
      INTO assignment_status
      FROM fees_studentfeeassignment
     WHERE id = NEW.student_fee_assignment_id
       FOR UPDATE;

    IF assignment_status IS DISTINCT FROM 'ACTIVE' THEN
        RAISE EXCEPTION 'Only active assignments can receive installments.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'installment_assignment_active_required';
    END IF;

    SELECT COALESCE(SUM(amount), 0)
      INTO assignment_total
      FROM fees_studentfeeassignmentitem
     WHERE assignment_id = NEW.student_fee_assignment_id;

    SELECT COALESCE(SUM(amount), 0)
      INTO scheduled_total
      FROM fees_installment
     WHERE student_fee_assignment_id = NEW.student_fee_assignment_id;

    IF scheduled_total + NEW.amount > assignment_total THEN
        RAISE EXCEPTION 'Installment schedule cannot exceed the assignment total.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'installment_total_not_exceeded';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER fees_installment_guard
BEFORE INSERT OR UPDATE OR DELETE ON fees_installment
FOR EACH ROW
EXECUTE FUNCTION fees_guard_installment();
"""

REVERSE_SQL = """
DROP TRIGGER fees_installment_guard ON fees_installment;
DROP FUNCTION fees_guard_installment();
"""


class Migration(migrations.Migration):

    dependencies = [
        ("fees", "0007_installment"),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL,
        ),
    ]
