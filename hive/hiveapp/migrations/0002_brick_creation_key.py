from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hiveapp', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='brick',
            name='creation_key',
            field=models.UUIDField(null=True, unique=True),
        ),
    ]
