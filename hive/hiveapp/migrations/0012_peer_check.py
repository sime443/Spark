import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hiveapp', '0011_history_decisions'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='PeerCheck',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('mode', models.CharField(choices=[('member', 'Member'), ('history', 'History check'), ('historian', 'Historian'), ('skeptic', 'Skeptic'), ('experimenter', 'Experimenter'), ('integrator', 'Integrator')], max_length=16)),
                ('requested', models.DateTimeField(auto_now_add=True)),
                ('sources', models.JSONField(default=list)),
                ('question', models.TextField(blank=True)),
                ('basis', models.TextField(blank=True)),
                ('asked', models.DateTimeField(null=True)),
                ('position', models.CharField(blank=True, choices=[('stand', 'Stands'), ('revise', 'Needs revision'), ('unknown', 'Unresolved')], max_length=8)),
                ('answer', models.TextField(blank=True)),
                ('evidence', models.TextField(blank=True)),
                ('answered', models.DateTimeField(null=True)),
                ('requested_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('result', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='peer_check', to='hiveapp.finding')),
            ],
        ),
    ]
