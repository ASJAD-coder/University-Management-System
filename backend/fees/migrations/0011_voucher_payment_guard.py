from django.db import migrations


FORWARD_SQL = """
CREATE OR REPLACE FUNCTION fees_guard_voucher() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    installment_amount numeric;
    installment_issue_date date;
    installment_due_date date;
    assignment_student_id bigint;
    assignment_status text;
    valid_payment_count integer;
    locked_voucher record;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Voucher records are historical and cannot be deleted.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'voucher_delete_forbidden';
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF current_setting('app.allow_voucher_issue', true) IS DISTINCT FROM 'on' THEN
            RAISE EXCEPTION 'Vouchers must be created through the issuance service.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_service_required';
        END IF;

        SELECT i.amount, i.voucher_issue_date, i.due_date, a.student_id, a.status
          INTO installment_amount, installment_issue_date, installment_due_date,
               assignment_student_id, assignment_status
          FROM fees_installment i
          JOIN fees_studentfeeassignment a
            ON a.id = i.student_fee_assignment_id
         WHERE i.id = NEW.installment_id
           FOR UPDATE;

        IF assignment_status IS DISTINCT FROM 'ACTIVE' THEN
            RAISE EXCEPTION 'Only active assignments can receive vouchers.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_assignment_active_required';
        END IF;

        IF NEW.student_id IS DISTINCT FROM assignment_student_id THEN
            RAISE EXCEPTION 'Voucher student must match the assignment student.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_student_match';
        END IF;

        IF installment_amount IS DISTINCT FROM NEW.amount_due THEN
            RAISE EXCEPTION 'Voucher amount must match the installment snapshot.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_amount_snapshot_match';
        END IF;

        IF installment_issue_date IS DISTINCT FROM NEW.issue_date THEN
            RAISE EXCEPTION 'Voucher issue date must match the installment snapshot.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_issue_date_snapshot_match';
        END IF;

        IF installment_due_date IS DISTINCT FROM NEW.due_date THEN
            RAISE EXCEPTION 'Voucher due date must match the installment snapshot.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_due_date_snapshot_match';
        END IF;

        IF EXISTS (
            SELECT 1
              FROM fees_voucher
             WHERE installment_id = NEW.installment_id
               AND is_void IS FALSE
               AND id IS DISTINCT FROM NEW.id
        ) THEN
            RAISE EXCEPTION 'Only one active voucher may exist per installment.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_active_unique_per_installment';
        END IF;

        RETURN NEW;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        IF current_setting('app.allow_voucher_void', true) IS DISTINCT FROM 'on' THEN
            RAISE EXCEPTION 'Voucher lifecycle changes must use the void service.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_void_service_required';
        END IF;

        IF OLD.is_void IS TRUE
           OR NEW.is_void IS NOT TRUE
           OR BTRIM(NEW.void_reason) = ''
           OR NEW.voided_at IS NULL
           OR NEW.voided_by_id IS NULL
           OR NEW.voucher_number IS DISTINCT FROM OLD.voucher_number
           OR NEW.installment_id IS DISTINCT FROM OLD.installment_id
           OR NEW.student_id IS DISTINCT FROM OLD.student_id
           OR NEW.amount_due IS DISTINCT FROM OLD.amount_due
           OR NEW.issue_date IS DISTINCT FROM OLD.issue_date
           OR NEW.due_date IS DISTINCT FROM OLD.due_date
           OR NEW.reference IS DISTINCT FROM OLD.reference
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Voucher issuance details are immutable; only voiding is allowed.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_immutable';
        END IF;

        SELECT *
          INTO locked_voucher
          FROM fees_voucher
         WHERE id = NEW.id
         FOR UPDATE;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'The voucher does not exist.'
                USING ERRCODE = 'foreign_key_violation';
        END IF;

        SELECT COUNT(*)
          INTO valid_payment_count
          FROM payments_payment
         WHERE voucher_id = NEW.id
           AND is_void IS FALSE;

        IF valid_payment_count > 0 THEN
            RAISE EXCEPTION 'A voucher with valid payments cannot be voided.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_void_with_valid_payments';
        END IF;

        RETURN NEW;
    END IF;

    RETURN NEW;
END;
$$;
"""

REVERSE_SQL = """
CREATE OR REPLACE FUNCTION fees_guard_voucher() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    installment_amount numeric;
    installment_issue_date date;
    installment_due_date date;
    assignment_student_id bigint;
    assignment_status text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Voucher records are historical and cannot be deleted.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'voucher_delete_forbidden';
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF current_setting('app.allow_voucher_issue', true) IS DISTINCT FROM 'on' THEN
            RAISE EXCEPTION 'Vouchers must be created through the issuance service.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_service_required';
        END IF;

        SELECT i.amount, i.voucher_issue_date, i.due_date, a.student_id, a.status
          INTO installment_amount, installment_issue_date, installment_due_date,
               assignment_student_id, assignment_status
          FROM fees_installment i
          JOIN fees_studentfeeassignment a
            ON a.id = i.student_fee_assignment_id
         WHERE i.id = NEW.installment_id
           FOR UPDATE;

        IF assignment_status IS DISTINCT FROM 'ACTIVE' THEN
            RAISE EXCEPTION 'Only active assignments can receive vouchers.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_assignment_active_required';
        END IF;

        IF NEW.student_id IS DISTINCT FROM assignment_student_id THEN
            RAISE EXCEPTION 'Voucher student must match the assignment student.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_student_match';
        END IF;

        IF installment_amount IS DISTINCT FROM NEW.amount_due THEN
            RAISE EXCEPTION 'Voucher amount must match the installment snapshot.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_amount_snapshot_match';
        END IF;

        IF installment_issue_date IS DISTINCT FROM NEW.issue_date THEN
            RAISE EXCEPTION 'Voucher issue date must match the installment snapshot.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_issue_date_snapshot_match';
        END IF;

        IF installment_due_date IS DISTINCT FROM NEW.due_date THEN
            RAISE EXCEPTION 'Voucher due date must match the installment snapshot.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_due_date_snapshot_match';
        END IF;

        IF EXISTS (
            SELECT 1
              FROM fees_voucher
             WHERE installment_id = NEW.installment_id
               AND is_void IS FALSE
               AND id IS DISTINCT FROM NEW.id
        ) THEN
            RAISE EXCEPTION 'Only one active voucher may exist per installment.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_active_unique_per_installment';
        END IF;

        RETURN NEW;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        IF current_setting('app.allow_voucher_void', true) IS DISTINCT FROM 'on' THEN
            RAISE EXCEPTION 'Voucher lifecycle changes must use the void service.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_void_service_required';
        END IF;

        IF OLD.is_void IS TRUE
           OR NEW.is_void IS NOT TRUE
           OR BTRIM(NEW.void_reason) = ''
           OR NEW.voided_at IS NULL
           OR NEW.voided_by_id IS NULL
           OR NEW.voucher_number IS DISTINCT FROM OLD.voucher_number
           OR NEW.installment_id IS DISTINCT FROM OLD.installment_id
           OR NEW.student_id IS DISTINCT FROM OLD.student_id
           OR NEW.amount_due IS DISTINCT FROM OLD.amount_due
           OR NEW.issue_date IS DISTINCT FROM OLD.issue_date
           OR NEW.due_date IS DISTINCT FROM OLD.due_date
           OR NEW.reference IS DISTINCT FROM OLD.reference
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION 'Voucher issuance details are immutable; only voiding is allowed.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'voucher_immutable';
        END IF;

        RETURN NEW;
    END IF;

    RETURN NEW;
END;
$$;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("fees", "0010_voucher_database_guards"),
        ("payments", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL,
        ),
    ]
