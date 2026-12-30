"""The optional, single operator helper cannot act as other contributors."""
import io
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .identity import ASSISTANT_NAME
from .models import Brick
from .nectar import build_id
from .work import set_archived


class LocalContributorTests(TestCase):
    def command(self, action, **kwargs):
        out = io.StringIO()
        call_command("local_helper", action, stdout=out, **kwargs)
        return out.getvalue()

    def enable(self):
        members = get_user_model().objects
        self.viewer = members.create_user("operator", is_staff=True, password="fixture-only")
        self.command("enable")
        return members.get(username=ASSISTANT_NAME)

    def test_only_explicit_enable_after_setup_can_create_a_helper(self):
        members = get_user_model().objects
        for action in ("enable", "queue"):
            with self.assertRaises(CommandError):
                self.command(action)
        self.assertFalse(members.exists())
        helper = self.enable()
        self.command("enable")
        self.assertEqual(members.count(), 2)
        self.assertTrue(helper.is_active)
        self.assertFalse(helper.has_usable_password() or helper.is_staff or helper.is_superuser)
        self.assertEqual(self.command("queue"), "")
        self.assertFalse(Brick.objects.exclude(pk=build_id()).exists())

    def test_helper_never_adopts_an_existing_member(self):
        members = get_user_model().objects
        members.create_user("operator", is_staff=True, password="fixture-only")
        existing = members.create_user(ASSISTANT_NAME.swapcase(), password="fixture-only")
        with self.assertRaises(CommandError):
            self.command("enable")
        existing.refresh_from_db()
        self.assertTrue(existing.check_password("fixture-only"))
        self.assertEqual(existing.last_name, "")
        self.assertEqual(members.count(), 2)

    def test_scoped_queue_does_not_disclose_other_assignments(self):
        helper = self.enable()
        def assigned(label):
            return Brick.objects.create(parent_id=build_id(), title=label, assignee=helper, state="working")
        requested = assigned("Window")
        assigned("Other work")
        self.assertEqual(len(self.command("queue").splitlines()), 2)
        row = json.loads(self.command("queue", task=requested.pk))
        self.assertEqual(row["task"], requested.pk)
        self.assertEqual(self.command("queue", task=build_id()), "")
        for invalid in ({"task":0}, {"task":-1}, {"task":10**18}, {"task_version":1}):
            with self.assertRaises(CommandError):
                self.command("queue", **invalid)

    def test_queue_only_returns_own_current_assignments_inside_workspace(self):
        helper = self.enable()
        task = Brick.objects.create(parent_id=build_id(), title="Current",
                                    assignee=helper, state="working")
        Brick.objects.create(parent_id=build_id(), title="Other contributor",
                             assignee=self.viewer, state="working")
        Brick.objects.create(parent_id=build_id(), title="Already returned",
                             assignee=helper, state="review")
        Brick.objects.create(title="Outside", assignee=helper, state="working")
        self.assertEqual(json.loads(self.command("queue"))["task"], task.pk)
        set_archived(self.viewer, task.pk, task.version, removed=True)
        self.assertEqual(self.command("queue"), "")

    def test_no_interactive_or_privileged_actor(self):
        helper = self.enable()
        for key in ("is_staff", "is_superuser", "is_active"):
            with self.subTest(key=key):
                setattr(helper, key, key != "is_active")
                helper.save()
                for action in ("queue", "enable"):
                    with self.assertRaises(CommandError):
                        self.command(action)
                setattr(helper, key, key == "is_active")
                helper.save()
        helper.set_password("fixture-only")
        helper.save()
        for action in ("queue", "enable"):
            with self.assertRaises(CommandError):
                self.command(action)

    def test_role_labels_and_attribution(self):
        helper = self.enable()
        self.client.force_login(self.viewer)
        team = self.client.get("/team/")
        self.assertContains(team, "AI contributor", count=1)
        self.assertNotContains(team, 'value="suspend"')
        self.assertEqual(self.client.post("/team/", {"action":"suspend","member_id":helper.pk}).status_code, 400)
        task = Brick.objects.create(parent_id=build_id(), title="Private task",
                                    assignee=helper, state="working")
        other = Brick.objects.create(parent_id=build_id(), title="Another member",
                                     assignee=self.viewer, state="working")
        with patch("sys.stdin") as source:
            source.buffer.read.return_value = b'{"message":"Verified on the isolated board"}'
            with self.assertRaises(CommandError):
                self.command("comment", task=other.pk, task_version=other.version)
            self.command("comment", task=task.pk, task_version=task.version)
        self.assertFalse(other.activity.exists())
        self.assertEqual(task.activity.get().actor, helper)
