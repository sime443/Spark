"""Private work on a versioned task. Only the final finding enters ordinary review."""
from django.conf import settings
from django.db import models
from django.db.models import Q


class Workshop(models.Model):
    task = models.ForeignKey("Brick", on_delete=models.PROTECT, related_name="+")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    version = models.PositiveIntegerField()
    revision = models.PositiveIntegerField(default=1)
    example = models.BooleanField(default=False)
    question = models.TextField()
    excerpt = models.TextField(blank=True)
    first = models.TextField()
    second = models.TextField()
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    cancelled = models.DateTimeField(null=True)
    finding = models.OneToOneField("Finding", null=True, on_delete=models.PROTECT, related_name="workshop")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "task"], condition=Q(cancelled=None, finding=None),
                                    name="one_open_workshop_per_member_task"),
            models.CheckConstraint(condition=Q(finding=None) | Q(cancelled=None, example=False),
                                   name="workshop_submission_is_real"),
        ]


class WorkshopStep(models.Model):
    class Role(models.TextChoices):
        FIRST = "first", "First worker"
        SECOND = "second", "Second worker"
        CHALLENGE = "challenge", "Challenge"
        HANDOFF = "handoff", "Handoff"

    workshop = models.ForeignKey(Workshop, on_delete=models.CASCADE, related_name="steps")
    role = models.CharField(max_length=9, choices=Role)
    run = models.OneToOneField("AgentRun", null=True, on_delete=models.PROTECT, related_name="+")
    # Only the owner's selected text becomes input to another role.
    answer = models.TextField(blank=True)
    completed = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["workshop", "role"], name="one_workshop_step_per_role"),
            models.CheckConstraint(condition=Q(role__in=["first", "second", "challenge", "handoff"]),
                                   name="workshop_role_is_known"),
            models.CheckConstraint(condition=Q(completed=None, answer="") | (Q(completed__isnull=False) & ~Q(answer="")),
                                   name="workshop_step_has_answer_iff_complete"),
        ]
