from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("academic", "0002_semester_semester_id_session_unique"),
        ("students", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql=(
                'ALTER TABLE "students_student" '
                'ADD CONSTRAINT "student_semester_session_match" '
                'FOREIGN KEY ("current_semester_id", "academic_session_id") '
                'REFERENCES "academic_semester" ("id", "academic_session_id");'
            ),
            reverse_sql=(
                'ALTER TABLE "students_student" '
                'DROP CONSTRAINT "student_semester_session_match";'
            ),
        ),
    ]
