from django.db import migrations


FORWARD_SQL = """
CREATE FUNCTION fees_guard_package_history() RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Fee packages cannot be deleted; deactivate them to preserve history.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'fee_package_delete_forbidden';
    END IF;

    IF OLD.is_active IS FALSE THEN
        RAISE EXCEPTION 'Archived fee packages cannot be changed or reactivated.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'fee_package_retired_immutable';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER fees_package_history_guard
BEFORE UPDATE OR DELETE ON fees_feepackage
FOR EACH ROW
EXECUTE FUNCTION fees_guard_package_history();

CREATE FUNCTION fees_guard_package_item_history() RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    package_id bigint;
    package_is_active boolean;
BEGIN
    IF TG_OP = 'INSERT' THEN
        package_id := NEW.fee_package_id;
    ELSE
        IF TG_OP = 'UPDATE'
           AND NEW.fee_package_id IS DISTINCT FROM OLD.fee_package_id THEN
            RAISE EXCEPTION 'A fee package item cannot be moved to a different package.'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'fee_package_item_package_immutable';
        END IF;
        package_id := OLD.fee_package_id;
    END IF;

    SELECT is_active
      INTO package_is_active
      FROM fees_feepackage
     WHERE id = package_id
       FOR UPDATE;

    IF package_is_active IS NOT TRUE THEN
        RAISE EXCEPTION 'Items cannot be changed on an archived fee package.'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'fee_package_item_retired_immutable';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER fees_package_item_history_guard
BEFORE INSERT OR UPDATE OR DELETE ON fees_feepackageitem
FOR EACH ROW
EXECUTE FUNCTION fees_guard_package_item_history();
"""

REVERSE_SQL = """
DROP TRIGGER fees_package_item_history_guard ON fees_feepackageitem;
DROP FUNCTION fees_guard_package_item_history();
DROP TRIGGER fees_package_history_guard ON fees_feepackage;
DROP FUNCTION fees_guard_package_history();
"""


class Migration(migrations.Migration):

    dependencies = [
        ("fees", "0003_alter_feecomponent_code_and_more"),
    ]

    operations = [
        migrations.RunSQL(
            sql=FORWARD_SQL,
            reverse_sql=REVERSE_SQL,
        ),
    ]
