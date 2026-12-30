"""Create the single workspace without seeding a project or a member."""
from django.db import migrations


def starter_workspace(apps, schema_editor):
    Brick = apps.get_model("hiveapp", "Brick")
    Brick.objects.using(schema_editor.connection.alias).create(
        creation_key="52055a18-e083-4509-b7d7-b5d82a02c998", state="group",
        title="My workspace",
        criteria="Share a question, try a solution together and leave a handoff for the next person.")


class Migration(migrations.Migration):
    dependencies = [("hiveapp", "0002_brick_creation_key")]
    operations = [migrations.RunPython(starter_workspace)]
