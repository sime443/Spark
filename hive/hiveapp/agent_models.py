"""Sponsored identities and one-task AI requests. Agents receive no sign-in rights."""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class Agent(models.Model):
    class Provider(models.TextChoices):
        MANUAL = "manual", "By hand"
        LOCAL = "local", "Local server"
        REMOTE = "remote", "Remote server"

    account = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="agent")
    sponsor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=40)
    provider = models.CharField(max_length=8, choices=Provider)
    label = models.CharField(max_length=400)
    # Fail closed if an operator changes the destination or model after registration.
    destination = models.CharField(max_length=64)
    created = models.DateTimeField(auto_now_add=True)
    retired = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("name"), "sponsor", condition=Q(retired=None),
                                    name="one_live_agent_name_per_sponsor"),
            models.CheckConstraint(condition=~Q(account=models.F("sponsor")), name="agent_needs_sponsor"),
        ]


class AgentRun(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        SENDING = "sending", "Sending"
        WAITING = "waiting", "Awaiting a pasted reply"
        DRAFT = "draft", "Private reply"
        PROPOSED = "proposed", "Shared for review"
        USED = "used", "Used"
        DECLINED = "declined", "Declined"
        CANCELLED = "cancelled", "Cancelled"
        FAILED = "failed", "Failed"

    # A request records the requester's consent for this immutable brief and route.
    agent = models.ForeignKey(Agent, on_delete=models.PROTECT, related_name="runs")
    task = models.ForeignKey("Brick", on_delete=models.PROTECT, related_name="agent_runs")
    version = models.PositiveIntegerField()
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    prompt = models.TextField()
    context = models.TextField(blank=True)
    created = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=12, choices=Status, default=Status.REQUESTED)
    # Only the sponsor can dispatch, enter the manual reply and share it.
    dispatched = models.DateTimeField(null=True)
    responded = models.DateTimeField(null=True)
    reply = models.TextField(blank=True)
    shared = models.DateTimeField(null=True)
    # Only the original requester can record a decision.
    decided = models.DateTimeField(null=True)
    note = models.TextField(blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    cancelled = models.DateTimeField(null=True)
    failed = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["agent", "task", "requester"], condition=Q(
                status__in=["requested", "sending", "waiting", "draft"]
            ), name="one_open_agent_request"),
        ]
