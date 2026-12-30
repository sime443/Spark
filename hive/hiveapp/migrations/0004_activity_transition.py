from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hiveapp', '0003_build_goal'),
    ]

    operations = [
        migrations.AddField(
            model_name='activity',
            name='transition',
            field=models.JSONField(null=True),
        ),
    ]
