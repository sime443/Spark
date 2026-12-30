"""Local links for hand-carried packets. The exchanged text stays on its task or finding."""
from django.conf import settings
from django.db import models
from django.db.models import Q


class ExchangeReceipt(models.Model):
    packet_id = models.UUIDField(unique=True)
    digest = models.CharField(max_length=64)
    type = models.CharField(max_length=8, choices=[("problem", "Problem"), ("proposal", "Proposal")])
    direction = models.CharField(max_length=8, choices=[("sent", "Sent"), ("received", "Received")])
    credit = models.CharField(max_length=80)
    brick = models.ForeignKey("Brick", on_delete=models.PROTECT, related_name="exchange_receipts")
    version = models.PositiveIntegerField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    finding = models.OneToOneField("Finding", null=True, on_delete=models.PROTECT, related_name="exchange_receipt")
    problem = models.ForeignKey("self", null=True, on_delete=models.PROTECT, related_name="proposals")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(direction__in=["sent", "received"]) & (
                    Q(type="problem", problem__isnull=True, finding__isnull=True) |
                    Q(type="proposal", problem__isnull=False, finding__isnull=False)
                ), name="exchange_matches_packet",
            ),
            models.UniqueConstraint(fields=["brick", "version"], condition=Q(type="problem", direction="sent"),
                                    name="one_export_per_problem_version"),
            models.UniqueConstraint(fields=["brick"], condition=Q(type="problem", direction="received"),
                                    name="one_problem_source_per_task"),
            models.UniqueConstraint(fields=["problem"], condition=Q(type="proposal", direction="received"),
                                    name="one_return_per_problem"),
        ]
