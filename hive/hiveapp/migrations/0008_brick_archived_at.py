from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hiveapp", "0007_board_check")]
    operations = [
        migrations.AddField(
            model_name="brick", name="archived_at",
            field=models.DateTimeField(blank=True, null=True),
        )
    ]
