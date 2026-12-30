from django.conf import settings
from django.db import models
from django.db.models import Q


class Brick(models.Model):
    class State(models.TextChoices):
        OPEN = "open", "Open"
        WORKING = "working", "In progress"
        REVIEW = "review", "In review"
        DONE = "done", "Accepted"
        GROUP = "group", "Split into tasks"

    title = models.CharField(max_length=160)
    criteria = models.TextField()
    parent = models.ForeignKey("self", null=True, on_delete=models.PROTECT, related_name="children")
    branch_of = models.ForeignKey("self", null=True, on_delete=models.PROTECT, related_name="branches")
    project = models.CharField(max_length=80, blank=True, null=True)
    reuse = models.ForeignKey("Finding", null=True, on_delete=models.PROTECT, related_name="uses")
    source = models.OneToOneField("Finding", null=True, on_delete=models.PROTECT, related_name="follow_up")
    creator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="assignments")
    state = models.CharField(max_length=12, choices=State, default=State.OPEN, db_index=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    creation_key = models.UUIDField(null=True, unique=True)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=(Q(state__in=["group", "open"], assignee__isnull=True)
                       | Q(state__in=["working", "review", "done"], assignee__isnull=False)),
            name="brick_state_matches_assignment",
        )]


class Finding(models.Model):
    class Kind(models.TextChoices):
        DELIVERY = "delivery", "Completed work"
        OBSERVATION = "observation", "Observation"
        COUNTEREXAMPLE = "counterexample", "Counterexample"
        DEAD_END = "dead_end", "Dead end"

    class Decision(models.TextChoices):
        PENDING = "pending", "Awaiting review"
        CHANGES = "changes", "Changes requested"
        ACCEPTED = "accepted", "Accepted"

    brick = models.ForeignKey(Brick, on_delete=models.PROTECT, related_name="findings")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=20, choices=Kind)
    summary = models.TextField()
    evidence = models.TextField()
    next_title = models.CharField(max_length=160, blank=True)
    next_criteria = models.TextField(blank=True)
    created = models.DateTimeField(auto_now_add=True)
    decision = models.CharField(max_length=12, choices=Decision, default=Decision.PENDING)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    note = models.TextField(blank=True)
    reviewed = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["brick"], condition=Q(decision="pending"), name="one_pending_per_brick"),
            models.CheckConstraint(condition=~Q(reviewer=models.F("author")), name="independent_reviewer"),
        ]


class PeerCheck(models.Model):
    """Bound to a specific submission. A reply can never overwrite the claim it checked."""

    class Mode(models.TextChoices):
        MEMBER = "member", "Member"
        HISTORY = "history", "History check"
        HISTORIAN = "historian", "Historian"
        SKEPTIC = "skeptic", "Skeptic"
        EXPERIMENTER = "experimenter", "Experimenter"
        INTEGRATOR = "integrator", "Integrator"

    class Position(models.TextChoices):
        STAND = "stand", "Stands"
        REVISE = "revise", "Needs revision"
        UNKNOWN = "unknown", "Unresolved"

    result = models.OneToOneField(Finding, on_delete=models.CASCADE, related_name="peer_check")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    mode = models.CharField(max_length=16, choices=Mode.choices)
    requested = models.DateTimeField(auto_now_add=True)
    # Bounded snapshots preserve what the peer saw even if someone unlinks a source.
    sources = models.JSONField(default=list)
    question = models.TextField(blank=True)
    basis = models.TextField(blank=True)
    asked = models.DateTimeField(null=True)
    position = models.CharField(max_length=8, choices=Position.choices, blank=True)
    answer = models.TextField(blank=True)
    evidence = models.TextField(blank=True)
    answered = models.DateTimeField(null=True)

    @classmethod
    def cancellations(cls):
        return Activity.objects.filter(
            transition__kind="peer", transition__stage="Cancelled", transition__check__gt=0,
        ).values("transition__check")

    @property
    def stage(self):
        if self.result.decision == Finding.Decision.CHANGES:
            return "Returned"
        if self.result.decision == Finding.Decision.ACCEPTED:
            return "Verified"
        if not self.asked:
            return "Awaiting peer"
        if not self.answered:
            cancelled = getattr(self, "handoff_cancelled", None)
            if cancelled is None:
                cancelled = self.cancellations().filter(brick_id=self.result.brick_id, transition__check=self.pk).exists()
            if cancelled:
                return "Cancelled"
            return "Awaiting author"
        if self.position != self.Position.STAND:
            return "Needs changes"
        return "Verify reply"

    @property
    def can_accept(self):
        return bool(self.answered and self.position == self.Position.STAND)


class Activity(models.Model):
    brick = models.ForeignKey(Brick, on_delete=models.PROTECT, related_name="activity")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    text = models.CharField(max_length=320)
    created = models.DateTimeField(auto_now_add=True)
    transition = models.JSONField(null=True)
    client_ref = models.UUIDField(null=True, unique=True)


class Invitation(models.Model):
    digest = models.CharField(max_length=64, unique=True)
    issuer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    expires = models.DateTimeField()
    consumed = models.DateTimeField(null=True)
    revoked = models.BooleanField(default=False)


class AccessWindow(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    start = models.DateTimeField()
    count = models.PositiveIntegerField()


class ReadPosition(models.Model):
    member = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    through = models.PositiveBigIntegerField(default=0)
    room_through = models.PositiveBigIntegerField(default=0)


class Attachment(models.Model):
    brick = models.ForeignKey(Brick, on_delete=models.PROTECT, related_name="images")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    finding = models.ForeignKey(Finding, null=True, on_delete=models.PROTECT, related_name="images")
    png = models.BinaryField()
    created = models.DateTimeField(auto_now_add=True)

    # Existing rows contain PNGs. Keep the binary column intact during upgrades.
    media_type = models.CharField(max_length=16, null=True)


class SolutionLike(models.Model):
    result = models.ForeignKey(Finding, on_delete=models.CASCADE, related_name="likes")
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["result", "member"], name="one_heart_per_result")]


class SolutionLink(models.Model):
    result = models.ForeignKey(Finding, on_delete=models.PROTECT, related_name="references")
    task = models.ForeignKey(Brick, on_delete=models.CASCADE, related_name="references")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=180)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["task", "result"], name="one_solution_link")]


class HistoryDecision(models.Model):
    """Confirmed planner choices only. Never copy a private draft into this record."""

    receipt = models.UUIDField(unique=True)
    action = models.CharField(max_length=8)
    offered = models.JSONField()
    source_id = models.PositiveBigIntegerField(null=True)
    result_id = models.PositiveBigIntegerField(null=True)
    task_id = models.PositiveBigIntegerField(null=True)
    created = models.DateTimeField(auto_now_add=True)


from .agent_models import Agent, AgentRun  # noqa: E402,F401


class NotebookEntry(models.Model):
    """Only entries shared by their author may become part of another member's view."""

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="entries")
    task = models.ForeignKey(Brick, null=True, on_delete=models.PROTECT, related_name="notebook")
    body = models.TextField()
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    shared = models.DateTimeField(null=True)
    version = models.PositiveIntegerField(default=1)
    reply_to = models.ForeignKey("self", null=True, on_delete=models.SET_NULL, related_name="responses")

    class Meta:
        indexes = [
            models.Index(fields=["author", "-updated"], name="personal_notes"),
            models.Index(fields=["task", "-shared"], name="task_notebook"),
        ]


from .exchange_models import ExchangeReceipt  # noqa: E402,F401
from .workshop_models import Workshop, WorkshopStep  # noqa: E402,F401
