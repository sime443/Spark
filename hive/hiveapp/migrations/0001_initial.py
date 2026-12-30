import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AccessWindow',
            fields=[
                ('key', models.CharField(max_length=64, primary_key=True, serialize=False)),
                ('start', models.DateTimeField()),
                ('count', models.PositiveIntegerField()),
            ],
        ),
        migrations.CreateModel(
            name='Brick',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('title', models.CharField(max_length=160)),
                ('criteria', models.TextField()),
                ('state', models.CharField(choices=[('open', 'Open'), ('working', 'In progress'), ('review', 'In review'), ('done', 'Accepted'), ('group', 'Split into tasks')], db_index=True, default='open', max_length=12)),
                ('version', models.PositiveIntegerField(default=1)),
                ('assignee', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='assignments', to=settings.AUTH_USER_MODEL)),
                ('creator', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('parent', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='children', to='hiveapp.brick')),
            ],
        ),
        migrations.CreateModel(
            name='Activity',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('text', models.CharField(max_length=320)),
                ('created', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('brick', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='activity', to='hiveapp.brick')),
            ],
        ),
        migrations.CreateModel(
            name='Finding',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(choices=[('delivery', 'Completed work'), ('observation', 'Observation'), ('counterexample', 'Counterexample'), ('dead_end', 'Dead end')], max_length=20)),
                ('summary', models.TextField()),
                ('evidence', models.TextField()),
                ('next_title', models.CharField(blank=True, max_length=160)),
                ('next_criteria', models.TextField(blank=True)),
                ('created', models.DateTimeField(auto_now_add=True)),
                ('decision', models.CharField(choices=[('pending', 'Awaiting review'), ('changes', 'Changes requested'), ('accepted', 'Accepted')], default='pending', max_length=12)),
                ('note', models.TextField(blank=True)),
                ('reviewed', models.DateTimeField(null=True)),
                ('author', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('brick', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='findings', to='hiveapp.brick')),
                ('reviewer', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddField(
            model_name='brick',
            name='source',
            field=models.OneToOneField(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='follow_up', to='hiveapp.finding'),
        ),
        migrations.CreateModel(
            name='Invitation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('digest', models.CharField(max_length=64, unique=True)),
                ('expires', models.DateTimeField()),
                ('consumed', models.DateTimeField(null=True)),
                ('revoked', models.BooleanField(default=False)),
                ('issuer', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name='finding',
            constraint=models.UniqueConstraint(condition=models.Q(('decision', 'pending')), fields=('brick',), name='one_pending_per_brick'),
        ),
        migrations.AddConstraint(
            model_name='finding',
            constraint=models.CheckConstraint(condition=models.Q(('reviewer', models.F('author')), _negated=True), name='independent_reviewer'),
        ),
        migrations.AddConstraint(
            model_name='brick',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('assignee__isnull', True), ('state__in', ['group', 'open'])), models.Q(('assignee__isnull', False), ('state__in', ['working', 'review', 'done'])), _connector='OR'), name='brick_state_matches_assignment'),
        ),
    ]
