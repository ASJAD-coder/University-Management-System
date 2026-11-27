from django.db import migrations


FORWARD_SQL = """
CREATE FUNCTION fees_guard_student_fee_assignment() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    student_program_id bigint;
    student_session_id bigint;
    package_program_id bigint;
    package_session_id bigint;
    package_is_active boolean;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Student fee assignments cannot be deleted.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'student_fee_assignment_delete_forbidden';
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF current_setting('app.allow_fee_assignment_snapshot', true) IS DISTINCT FROM 'on' THEN
            RAISE EXCEPTION 'Assignments must be created through the snapshot service.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'student_fee_assignment_service_required';
        END IF;
        IF NEW.status <> 'ACTIVE' OR NEW.snapshot_locked THEN
            RAISE EXCEPTION 'New assignments must begin as active, unsealed snapshots.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'student_fee_assignment_initial_state';
        END IF;

        SELECT program_id, academic_session_id
          INTO student_program_id, student_session_id
          FROM students_student
         WHERE id = NEW.student_id
           FOR UPDATE;
        SELECT program_id, academic_session_id, is_active
          INTO package_program_id, package_session_id, package_is_active
          FROM fees_feepackage
         WHERE id = NEW.fee_package_id
           FOR UPDATE;

        IF package_is_active IS NOT TRUE THEN
            RAISE EXCEPTION 'Archived fee packages cannot be assigned.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'student_fee_assignment_active_package_required';
        END IF;
        IF student_program_id IS DISTINCT FROM package_program_id THEN
            RAISE EXCEPTION 'The package program must match the student program.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'student_fee_assignment_program_match';
        END IF;
        IF student_session_id IS DISTINCT FROM package_session_id THEN
            RAISE EXCEPTION 'The package session must match the student session.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'student_fee_assignment_session_match';
        END IF;
        RETURN NEW;
    END IF;

    IF OLD.snapshot_locked IS FALSE AND NEW.snapshot_locked IS TRUE
       AND current_setting('app.allow_fee_assignment_snapshot', true) = 'on'
       AND NEW.student_id = OLD.student_id
       AND NEW.fee_package_id = OLD.fee_package_id
       AND NEW.assigned_at = OLD.assigned_at
       AND NEW.status = OLD.status
       AND NEW.notes = OLD.notes THEN
        RETURN NEW;
    END IF;

    IF OLD.snapshot_locked IS NOT TRUE
       OR NEW.snapshot_locked IS NOT TRUE
       OR NEW.student_id IS DISTINCT FROM OLD.student_id
       OR NEW.fee_package_id IS DISTINCT FROM OLD.fee_package_id
       OR NEW.assigned_at IS DISTINCT FROM OLD.assigned_at
       OR NEW.created_at IS DISTINCT FROM OLD.created_at
       OR NOT (
           NEW.status = OLD.status
           OR (OLD.status = 'ACTIVE' AND NEW.status = 'VOIDED')
       ) THEN
        RAISE EXCEPTION 'Assignment financial references and lifecycle are immutable.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'student_fee_assignment_immutable';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER fees_student_fee_assignment_guard
BEFORE INSERT OR UPDATE OR DELETE ON fees_studentfeeassignment
FOR EACH ROW
EXECUTE FUNCTION fees_guard_student_fee_assignment();

CREATE FUNCTION fees_guard_student_fee_assignment_item() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    assignment_is_locked boolean;
    assignment_status text;
    assignment_package_id bigint;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Assignment snapshot items cannot be changed or deleted.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'student_fee_assignment_item_immutable';
    END IF;

    IF current_setting('app.allow_fee_assignment_snapshot', true) IS DISTINCT FROM 'on' THEN
        RAISE EXCEPTION 'Assignment items must be created through the snapshot service.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'student_fee_assignment_item_service_required';
    END IF;

    SELECT snapshot_locked, status, fee_package_id
      INTO assignment_is_locked, assignment_status, assignment_package_id
      FROM fees_studentfeeassignment
     WHERE id = NEW.assignment_id
       FOR UPDATE;

    IF assignment_is_locked IS NOT FALSE OR assignment_status <> 'ACTIVE' THEN
        RAISE EXCEPTION 'Items may only be added while an assignment snapshot is being built.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'student_fee_assignment_item_build_only';
    END IF;

    IF NOT EXISTS (
        SELECT 1
          FROM fees_feepackageitem package_item
          JOIN fees_feecomponent component
            ON component.id = package_item.fee_component_id
         WHERE package_item.fee_package_id = assignment_package_id
           AND package_item.fee_component_id = NEW.fee_component_id
           AND package_item.amount = NEW.package_amount
           AND component.name = NEW.fee_component_name
           AND component.code = NEW.fee_component_code
    ) THEN
        RAISE EXCEPTION 'Assignment item must snapshot a component from its fee package.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'student_fee_assignment_item_source_match';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER fees_student_fee_assignment_item_guard
BEFORE INSERT OR UPDATE OR DELETE ON fees_studentfeeassignmentitem
FOR EACH ROW
EXECUTE FUNCTION fees_guard_student_fee_assignment_item();

CREATE FUNCTION fees_assert_student_fee_assignment_snapshot() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    current_locked boolean;
    package_item_count bigint;
    snapshot_item_count bigint;
BEGIN
    SELECT snapshot_locked
      INTO current_locked
      FROM fees_studentfeeassignment
     WHERE id = NEW.id;

    SELECT count(*)
      INTO package_item_count
      FROM fees_feepackageitem
     WHERE fee_package_id = NEW.fee_package_id;
    SELECT count(*)
      INTO snapshot_item_count
      FROM fees_studentfeeassignmentitem
     WHERE assignment_id = NEW.id;

    IF current_locked IS NOT TRUE OR package_item_count = 0
       OR package_item_count <> snapshot_item_count THEN
        RAISE EXCEPTION 'The assignment snapshot must include every package item.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'student_fee_assignment_snapshot_complete';
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER fees_student_fee_assignment_snapshot_complete
AFTER UPDATE OF snapshot_locked ON fees_studentfeeassignment
FOR EACH ROW
WHEN (NEW.snapshot_locked IS TRUE)
EXECUTE FUNCTION fees_assert_student_fee_assignment_snapshot();

CREATE FUNCTION fees_protect_assigned_student_relationships() RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF (
        NEW.program_id IS DISTINCT FROM OLD.program_id
        OR NEW.academic_session_id IS DISTINCT FROM OLD.academic_session_id
    ) AND EXISTS (
        SELECT 1
          FROM fees_studentfeeassignment
         WHERE student_id = OLD.id
    ) THEN
        RAISE EXCEPTION 'Student program/session cannot change while fee assignments exist.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'student_fee_assignment_student_reference_immutable';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER fees_student_assignment_reference_guard
BEFORE UPDATE OF program_id, academic_session_id ON students_student
FOR EACH ROW
EXECUTE FUNCTION fees_protect_assigned_student_relationships();

CREATE FUNCTION fees_protect_assigned_package_relationships() RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF (
        NEW.program_id IS DISTINCT FROM OLD.program_id
        OR NEW.academic_session_id IS DISTINCT FROM OLD.academic_session_id
    ) AND EXISTS (
        SELECT 1
          FROM fees_studentfeeassignment
         WHERE fee_package_id = OLD.id
    ) THEN
        RAISE EXCEPTION 'Package program/session cannot change while student assignments exist.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'student_fee_assignment_package_reference_immutable';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER fees_package_assignment_reference_guard
BEFORE UPDATE OF program_id, academic_session_id ON fees_feepackage
FOR EACH ROW
EXECUTE FUNCTION fees_protect_assigned_package_relationships();
"""

REVERSE_SQL = """
DROP TRIGGER fees_package_assignment_reference_guard ON fees_feepackage;
DROP FUNCTION fees_protect_assigned_package_relationships();
DROP TRIGGER fees_student_assignment_reference_guard ON students_student;
DROP FUNCTION fees_protect_assigned_student_relationships();
DROP TRIGGER fees_student_fee_assignment_snapshot_complete ON fees_studentfeeassignment;
DROP FUNCTION fees_assert_student_fee_assignment_snapshot();
DROP TRIGGER fees_student_fee_assignment_item_guard ON fees_studentfeeassignmentitem;
DROP FUNCTION fees_guard_student_fee_assignment_item();
DROP TRIGGER fees_student_fee_assignment_guard ON fees_studentfeeassignment;
DROP FUNCTION fees_guard_student_fee_assignment();
"""


class Migration(migrations.Migration):

    dependencies = [
        ("fees", "0005_studentfeeassignment_studentfeeassignmentitem_and_more"),
        ("students", "0002_student_semester_session_constraint"),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL,
        ),
    ]
