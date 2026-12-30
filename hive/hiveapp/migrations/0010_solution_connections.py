import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hiveapp', '0009_collaboration'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='attachment',
            name='media_type',
            field=models.CharField(max_length=16, null=True),
        ),
        migrations.CreateModel(
            name='SolutionLike',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('member', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
                ('result', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='likes', to='hiveapp.finding')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('result', 'member'), name='one_heart_per_result')],
            },
        ),
        migrations.CreateModel(
            name='SolutionLink',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('reason', models.CharField(max_length=180)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('result', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='references', to='hiveapp.finding')),
                ('task', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='references', to='hiveapp.brick')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('task', 'result'), name='one_solution_link')],
            },
        ),
    ]
