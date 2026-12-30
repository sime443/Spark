from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.utils.timezone import now

from . import work
from .models import Activity, Agent, AgentRun, Brick, Finding, NotebookEntry
from .nectar import build_id
from .recall import retrieve


class NotebookAccess(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="owner", password=uuid4().hex, is_staff=True)
        self.writer = User.objects.create_user(username="writer", password=uuid4().hex)
        self.first = Client()
        self.first.force_login(self.owner)
        self.other = Client()
        self.other.force_login(self.writer)
        self.task = Brick.objects.create(parent_id=build_id(), creator=self.writer, title="Night windows",
                                         criteria="Make text legible in low light")
        self.hidden = Brick.objects.create(title="Separate workspace", criteria="For a different team")

    def create(self, body, **more):
        result = self.other.post("/notebook/", {"action":"create", "task":self.task.pk, "body":body, **more})
        self.assertEqual(result.status_code, 200)
        return result.json()["note"]

    def change(self, action, entry, status=200, **extra):
        r = self.other.post("/notebook/", {"action":action, "id":entry["id"], "version":entry["version"], **extra})
        self.assertEqual(r.status_code, status)
        return r.json().get("note")

    def search(self, user, query, private=False):
        result = user.post("/notebook/recall/", {"query":query, "includePrivate":"yes" if private else "no"})
        self.assertEqual(result.status_code, 200)
        return result.json()

    def test_owner_cannot_read_private_entries_even_by_id(self):
        note = self.create("gossamer > linen", consent="yes", shared="yes")
        self.assertFalse(note["shared"])
        self.assertFalse(self.first.get("/notebook/", {"note":note["id"]}).json()["notes"])
        self.assertNotContains(self.first.get("/progress/data/"), "gossamer")
        self.assertFalse(Activity.objects.exists())
        self.assertFalse(self.search(self.first, "gossamer", True)["graph"])
        self.assertFalse(self.search(self.other, "gossamer")["graph"])
        self.assertEqual(self.search(self.other, "gossamer", True)["graph"][0]["id"], note["id"])
        for action in ("edit", "share", "delete", "withdraw"):
            response = self.first.post("/notebook/", {"action":action, "id":note["id"], "version":1,
                                       "body":"other", "consent":"yes"})
            self.assertEqual(response.status_code, 404)
        for c, count in [(self.first, 0), (self.other, 1)]:
            data = c.get("/progress/data/").json()
            task = next(t for t in data["tasks"] if t["id"] == self.task.pk)
            self.assertEqual(task["myNoteCount"], count)

    def test_explicit_share_and_withdraw(self):
        note = self.create("gossamer > linen")
        self.change("share", note, 400)
        edit = self.change("edit", note, body="gossamer > cotton")
        self.change("share", note, 409, consent="yes")
        shared = self.change("share", edit, consent="yes")
        result = self.search(self.first, "gossamer")["graph"][0]
        self.assertEqual((result["id"], result["body"]), (shared["id"], "gossamer > cotton"))
        self.change("edit", shared, 409, body="new version")
        self.assertNotContains(self.first.get("/progress/data/"), "gossamer")
        self.assertEqual(self.first.get("/notebook/").json()["notes"][0]["id"], shared["id"])
        copy = self.change("withdraw", shared)
        self.assertFalse(copy["shared"])
        self.assertNotEqual(copy["id"], shared["id"])
        self.assertFalse(self.search(self.first, "gossamer")["graph"])
        self.assertNotContains(self.first.get("/progress/data/"), "gossamer")
        self.assertFalse(self.first.get("/notebook/").json()["notes"])
        self.assertEqual(self.search(self.other, "gossamer", True)["graph"][0]["id"], copy["id"])
        self.change("delete", copy)
        self.assertFalse(NotebookEntry.objects.exists())

    def test_a_mention_is_not_a_reply(self):
        note = self.change("share", self.create("gossamer > linen"), consent="yes")
        work.discuss(self.owner, self.task.pk, 1, f"writer mentioned note {note['id']}")
        self.assertEqual(self.search(self.first, "gossamer")["replies"], 0)
        reply = self.create("Is there a better fabric?", replyTo=note["id"])
        self.assertEqual(self.search(self.other, "gossamer", True)["replies"], 0)
        self.change("share", reply, consent="yes")
        result = self.search(self.first, "gossamer")
        self.assertEqual(result["replies"], 1)
        self.assertEqual(result["chimera"][0]["id"], reply["id"])
        self.assertIn("replied", result["chimera"][0]["why"])
        self.change("withdraw", note)
        self.assertEqual(self.search(self.first, "gossamer")["replies"], 0)
        self.assertIsNone(self.first.get("/notebook/").json()["notes"][0]["replyTo"])

    def test_detaching_a_reply_invalidates_its_sharing_form(self):
        parent = self.change("share", self.create("Check the old sign"), consent="yes")
        wrong = self.other.post("/notebook/", {"action":"create", "body":"Mismatch",
            "task":build_id(), "replyTo":parent["id"]})
        self.assertEqual(wrong.status_code, 409)
        reply = self.create("Sensitive reply", replyTo=parent["id"])
        self.change("withdraw", parent)
        self.change("share", reply, 409, consent="yes")
        new = self.other.get("/notebook/", {"note":reply["id"]}).json()["notes"][0]
        self.assertIsNone(new["replyTo"])
        self.assertEqual(new["version"], reply["version"] + 1)
        self.assertFalse(new["shared"])
        self.assertFalse(self.first.get("/notebook/").json()["notes"])

    def test_mismatch_and_scope(self):
        NotebookEntry.objects.create(author=self.writer, task=self.hidden, body="gossamer tests")
        self.assertEqual(self.other.post("/notebook/", {"action":"create", "task":self.hidden.pk,
                                                        "body":"x"}).status_code, 404)
        self.assertEqual(self.other.get("/notebook/").json()["notes"], [])
        self.assertFalse(self.search(self.other, "gossamer", True)["graph"])
        self.assertFalse(self.search(self.first, "#" + str(self.hidden.pk))["graph"])
        self.assertEqual(self.other.post("/notebook/", {"action":"create", "body":"x" * 4001}).status_code, 400)
        self.assertEqual(self.other.post("/notebook/recall/", {"query":""}).status_code, 400)
        self.assertEqual(Client().get("/notebook/").status_code, 302)
        self.assertEqual(Client().post("/notebook/recall/", {"query":"x"}).status_code, 302)

    @patch("hiveapp.recall.WINDOW", 1)
    def test_exact_references_beyond_recent_history(self):
        helper = Agent.objects.create(account=get_user_model().objects.create_user("helper"),
            sponsor=self.writer, name="Guide", provider="manual", label="By hand")
        for task in (self.task, Brick.objects.create(parent_id=build_id(), title="Other task")):
            comment = Activity.objects.create(brick=task, actor=self.owner, text="Watch the entrance",
                transition={"kind":"comment", "message":"Watch the entrance"})
            result = Finding.objects.create(author=self.writer, brick=task, summary="Long evening")
            run = AgentRun.objects.create(agent=helper, task=task, version=1, requester=self.owner,
                prompt="keep this private", reply="Raise the shade", status="proposed", shared=now())
            note = self.change("share", self.create("Another note"), consent="yes")
            if task == self.task:
                first = [("task", task.pk), ("comment",comment.pk), ("finding",result.pk),
                         ("proposal",run.pk), ("note",note["id"])]
        query = ", ".join(f"{kind} {pk}" for kind, pk in first).replace("comment", "message")
        found = self.search(self.first, query + f", task {task.pk}")
        self.assertEqual(len(found["clipped"]), 5)
        self.assertEqual(found["searched"], 10)
        self.assertEqual([(item["kind"], item["id"]) for item in found["graph"]], first)
        self.assertTrue(all(item["why"] == "Direct reference" for item in found["graph"]))
        self.assertNotIn("keep this private", str(found))
        self.assertEqual(self.search(self.other, str(self.task.pk))["graph"][0]["id"], self.task.pk)
        self.assertEqual(self.search(self.other, f"#{task.pk}, #{task.pk}")["searched"], 5)

    @patch("hiveapp.recall.WINDOW", 1)
    def test_exact_lookup_cannot_restore_withdrawn_or_out_of_scope_sources(self):
        private = self.create("Private > material")
        shared = self.change("share", self.create("Ship at dusk"), consent="yes")
        self.change("share", self.create("Recent note"), consent="yes")
        self.assertFalse(self.search(self.first, f"note {private['id']}", True)["graph"])
        self.assertFalse(self.search(self.other, f"note {private['id']}")["graph"])
        self.assertEqual(self.search(self.other, f"note {private['id']}", True)["graph"][0]["id"], private["id"])
        self.assertEqual(self.search(self.first, f"note {shared['id']}")["graph"][0]["body"], "Ship at dusk")
        self.change("withdraw", shared)
        self.assertFalse(self.search(self.first, f"note {shared['id']}")["graph"])
        self.assertFalse(self.search(self.first, f"#{self.hidden.pk}")["graph"])
        work.set_archived(self.owner, self.task.pk, 1, removed=True)
        hidden = self.search(self.other, f"#{self.task.pk}, note {private['id']}", True)
        self.assertEqual([hidden["graph"], hidden["chimera"]], [[], []])

    def test_direct_and_alternative_provenance(self):
        dead = Finding.objects.create(brick=self.task, author=self.writer, kind="dead_end",
                                     summary="Too bright", evidence="A strong glare in daylight")
        response = retrieve(self.owner, "Night windows")
        self.assertEqual(response["graph"][0]["kind"], "task")
        self.assertEqual(response["chimera"][0]["kind"], "finding")
        self.assertEqual(response["chimera"][0]["id"], dead.pk)
        self.assertEqual(retrieve(self.owner, "g0ss4m3r")["chimera"], [])
        work.set_archived(self.owner, self.task.pk, 1, removed=True)
        self.assertFalse(self.search(self.first, "Night windows")["graph"])
