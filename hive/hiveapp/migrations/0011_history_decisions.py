from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hiveapp', '0010_solution_connections'),
    ]

    operations = [
        migrations.CreateModel(
            name='HistoryDecision',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('receipt', models.UUIDField(unique=True)),
                ('action', models.CharField(max_length=8)),
                ('offered', models.JSONField()),
                ('source_id', models.PositiveBigIntegerField(null=True)),
                ('result_id', models.PositiveBigIntegerField(null=True)),
                ('task_id', models.PositiveBigIntegerField(null=True)),
                ('created', models.DateTimeField(auto_now_add=True)),
            ],
        ),
    ]
