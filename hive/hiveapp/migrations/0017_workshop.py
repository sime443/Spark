import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hiveapp', '0016_exchange'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Workshop',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('version', models.PositiveIntegerField()),
                ('revision', models.PositiveIntegerField(default=1)),
                ('example', models.BooleanField(default=False)),
                ('question', models.TextField()),
                ('excerpt', models.TextField(blank=True)),
                ('first', models.TextField()),
                ('second', models.TextField()),
                ('created', models.DateTimeField(auto_now_add=True)),
                ('updated', models.DateTimeField(auto_now=True)),
                ('cancelled', models.DateTimeField(null=True)),
                ('finding', models.OneToOneField(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='workshop', to='hiveapp.finding')),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('task', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='hiveapp.brick')),
            ],
        ),
        migrations.CreateModel(
            name='WorkshopStep',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('role', models.CharField(choices=[('first', 'First worker'), ('second', 'Second worker'), ('challenge', 'Challenge'), ('handoff', 'Handoff')], max_length=9)),
                ('answer', models.TextField(blank=True)),
                ('completed', models.DateTimeField(null=True)),
                ('run', models.OneToOneField(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='hiveapp.agentrun')),
                ('workshop', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='steps', to='hiveapp.workshop')),
            ],
        ),
        migrations.AddConstraint(
            model_name='workshop',
            constraint=models.UniqueConstraint(condition=models.Q(('cancelled', None), ('finding', None)), fields=('owner', 'task'), name='one_open_workshop_per_member_task'),
        ),
        migrations.AddConstraint(
            model_name='workshop',
            constraint=models.CheckConstraint(condition=models.Q(('finding', None), models.Q(('cancelled', None), ('example', False)), _connector='OR'), name='workshop_submission_is_real'),
        ),
        migrations.AddConstraint(
            model_name='workshopstep',
            constraint=models.UniqueConstraint(fields=('workshop', 'role'), name='one_workshop_step_per_role'),
        ),
        migrations.AddConstraint(
            model_name='workshopstep',
            constraint=models.CheckConstraint(condition=models.Q(('role__in', ['first', 'second', 'challenge', 'handoff'])), name='workshop_role_is_known'),
        ),
        migrations.AddConstraint(
            model_name='workshopstep',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('answer', ''), ('completed', None)), models.Q(('completed__isnull', False), models.Q(('answer', ''), _negated=True)), _connector='OR'), name='workshop_step_has_answer_iff_complete'),
        ),
    ]
