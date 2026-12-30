"""An original sentence, a reply and a decision each have their own visible record."""
import secrets
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase

from . import work
from .models import Activity, Brick, ReadPosition
from .nectar import build_id
from .recall import retrieve


class TeamConversation(TestCase):
    def setUp(self):
        User = get_user_model()
        self.a = User.objects.create_user(username="river", password=secrets.token_urlsafe(27), is_staff=True)
        self.b = User.objects.create_user(username="stone", password=secrets.token_urlsafe(27))
        self.root = Brick.objects.get(pk=build_id())
        self.task = Brick.objects.create(parent=self.root, title="Label finishes", criteria="Verify at dusk")

    def send(self, actor, body, status=200, **extra):
        self.client.force_login(actor)
        data = {"action":"send", "ticket": str(uuid4()), "message": body, **extra}
        res = self.client.post("/colab/", data)
        self.assertEqual(res.status_code, status)
        return res.json().get("message")

    def test_inbox_and_idempotent_submit(self):
        self.assertEqual(self.client.get("/colab/").status_code, 302)
        key = str(uuid4())
        m = self.send(self.a, "Can we read the display?", ticket=key)
        self.assertFalse(m["task"])
        self.assertEqual(m, self.send(self.a, "Can we read the display?", ticket=key))
        self.send(self.b, "Same key from a different sender", 409, ticket=key)
        self.assertEqual(Activity.objects.count(), 1)
        self.assertTrue(self.client.get("/updates/?signals=1").json()["roomUnread"])
        self.assertEqual(self.client.post("/colab/", {"action":"read", "through":m["id"]}).json()["through"], m["id"])
        self.assertFalse(self.client.get("/updates/?signals=1").json()["roomUnread"])
        self.assertEqual(ReadPosition.objects.get(member=self.b).through, 0)
        self.send(self.b, "x" * 301, 400)
        self.send(self.b, "", 400)
        self.send(self.b, "Missing key", 400, ticket="")
        self.assertEqual(Activity.objects.count(), 1)

    def test_real_replies_inherit_task_but_mentions_do_not(self):
        msg = work.discuss(self.a, self.task.pk, 1, "The surface is glossy.")
        self.send(self.b, "I mentioned river", task=self.task.pk)
        self.assertEqual(retrieve(self.b, "surface")["replies"], 0)
        self.send(self.b, "Wrong task", 409, task=self.root.pk, replyTo=msg.pk)
        answer = self.send(self.b, "Check the viewing angle", replyTo=msg.pk)
        for ref in (f"message {msg.pk}", f"comment #{msg.pk}"):
            first = retrieve(self.b, ref)["graph"][0]
            self.assertEqual((first["kind"], first["id"], first["why"]), ("comment", msg.pk, "Direct reference"))
        first = retrieve(self.b, str(self.task.pk))["graph"][0]
        self.assertEqual((first["kind"], first["id"]), ("task", self.task.pk))
        self.assertEqual(answer["task"], self.task.pk)
        self.assertEqual(answer["parent"]["author"], "river")
        self.assertEqual(retrieve(self.b, "surface")["replies"], 1)
        self.assertEqual(retrieve(self.b, "surface")["chimera"][0]["id"], answer["id"])
        board = self.client.get("/progress/data/").json()
        self.assertEqual(board["history"][-1]["delta"]["replyTo"], msg.pk)
        self.assertEqual(self.client.get("/colab/", {"message":answer["id"]}).json()["messages"], [answer])

    def test_replies_can_follow_a_conversation_after_split(self):
        msg = self.send(self.b, "Pearlescent finish", task=self.task.pk)
        work.split(self.a, self.task.pk, 1, [("Matte", "Check A"), ("Gloss", "Check B")], "open", [])
        self.send(self.a, "New thread", 409, task=self.task.pk)
        answer = self.send(self.a, "Readability", replyTo=msg["id"])
        self.assertEqual(answer["replyTo"], msg["id"])
        self.assertIn("message", retrieve(self.a, "pearlescent")["chimera"][0]["why"])
        self.assertIn("message", retrieve(self.a, "readability")["chimera"][0]["why"])

    def test_from_message_to_task_or_rollback(self):
        message = self.send(self.a, "Shall we compare the filters?")
        base = f"/tasks/{self.root.pk}/act/"
        data = {"action":"split", "version":self.root.version, "mode":"open", "piece_title":"Compare filters",
                "piece_criteria":"Check both at night.", "colab_message":message["id"]+900}
        self.assertEqual(self.client.post(base, data).status_code, 409)
        self.assertFalse(Brick.objects.filter(title="Compare filters").exists())
        data["colab_message"] = message["id"]
        result = self.client.post(base, data, HTTP_X_SPARK="workspace")
        self.assertEqual(result.status_code, 200)
        pk = result.json()["created"]
        board = self.client.get("/progress/data/").json()
        self.assertEqual(next(t for t in board["tasks"] if t["id"]==pk)["fromMessage"], message["id"])
        self.assertEqual(retrieve(self.b, "filters")["replies"], 0)

    def test_conversation_is_scoped_and_archiving_is_respected(self):
        other = Brick.objects.create(title="Separate", criteria="not part of this workspace")
        original = self.send(self.b, "First test", task=self.task.pk)
        self.send(self.b, "Elsewhere", 404, task=other.pk)
        work.set_archived(self.a, self.task.pk, 1, removed=True)
        self.send(self.b, "Stale", 409, replyTo=original["id"])
        self.assertEqual(self.client.get("/colab/").json()["messages"], [])
        self.assertEqual(self.client.post("/colab/", {"action":"read", "through":original["id"]}).status_code, 404)
        self.assertEqual(retrieve(self.a, "first")["graph"], [])

    def test_paging_has_no_gap(self):
        Activity.objects.bulk_create([Activity(actor=self.a, brick=self.root, text=str(n),
                                     transition={"kind":"comment", "message":str(n)}) for n in range(50)])
        self.client.force_login(self.b)
        page = self.client.get("/colab/").json()
        self.assertTrue(page["more"])
        self.assertEqual(page["messages"][0]["body"], "10")
        early = self.client.get("/colab/", {"before": page["messages"][0]["id"]}).json()
        self.assertEqual([m["body"] for m in early["messages"]], list(map(str, range(10))))
        later = self.client.get("/colab/", {"after":early["messages"][-1]["id"]}).json()
        self.assertEqual(page["messages"], later["messages"])
        self.assertFalse(later["more"])
