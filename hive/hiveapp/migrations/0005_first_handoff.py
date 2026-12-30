"""Keep schema numbering without creating a demonstration backlog."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("hiveapp", "0004_activity_transition")]
    operations = []
